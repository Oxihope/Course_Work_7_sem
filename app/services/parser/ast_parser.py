"""AST parser for Python/FastAPI projects.

The parser never executes analysed code. It builds an AST, finds route
decorators, extracts parameters and Pydantic models, and returns a stable
API specification.
"""

from __future__ import annotations

import ast
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

from app.models.domain import (
    ApiSpec,
    EndpointSpec,
    FieldSpec,
    ModelSpec,
    ParameterLocation,
    ParameterSpec,
)

logger = logging.getLogger(__name__)

HTTP_METHODS = {"get", "post", "put", "patch", "delete", "options", "head"}
SKIP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "node_modules",
    "storage",
    "build",
    "dist",
    ".eggs",
}
SKIP_PARAMETER_TYPES = {"Request", "WebSocket", "BackgroundTasks", "Response"}
DEPENDENCY_PARAMETER_NAMES = {"session", "current_user", "db", "background_tasks", "token"}
DEPENDENCY_TYPE_NAMES = {"SessionDep", "CurrentUser", "TokenDep", "DBDep"}


def _annotation_to_str(node: ast.AST | None) -> str:
    if node is None:
        return "Any"
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    try:
        return ast.unparse(node)
    except Exception:  # pragma: no cover - extremely defensive
        return "Any"


def _base_type_from_str(annotation: str) -> str:
    value = annotation.strip().strip("'\"")
    value = re.sub(r"\s+", " ", value).strip()

    # Annotated[X, ...] -> X
    if value.startswith("Annotated[") and value.endswith("]"):
        inner = value[len("Annotated[") : -1]
        depth = 0
        for index, char in enumerate(inner):
            if char in "[(":
                depth += 1
            elif char in ")]":
                depth -= 1
            elif char == "," and depth == 0:
                value = inner[:index].strip()
                break
        else:  # pragma: no cover - malformed annotation
            value = inner.strip()

    # Optional[X] -> X
    match = re.match(r"Optional\[(.+)\]$", value)
    if match:
        value = match.group(1).strip()

    # X | None -> X
    value = re.sub(r"\s*\|\s*None\b", "", value).strip()

    # list[X], List[X], Sequence[X] -> X
    match = re.match(r"(?:list|List|Sequence|Iterable|set|Set)\[(.+)\]$", value)
    if match:
        value = match.group(1).strip()

    return value.strip().strip("'\"")


def _base_type_from_node(node: ast.AST | None) -> str:
    if node is None:
        return "Any"
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return _base_type_from_str(node.value)
    if isinstance(node, ast.Subscript):
        container = _call_name(node.value)
        if container == "Annotated":
            elements = node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]
            return _base_type_from_node(elements[0]) if elements else "Any"
        if container in {"Optional", "list", "List", "Sequence", "Iterable", "set", "Set"}:
            return _base_type_from_node(node.slice)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        if isinstance(node.right, ast.Constant) and node.right.value is None:
            return _base_type_from_node(node.left)
        if isinstance(node.left, ast.Constant) and node.left.value is None:
            return _base_type_from_node(node.right)
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return _base_type_from_str(_annotation_to_str(node))


def _is_list_node(node: ast.AST | None) -> bool:
    if node is None:
        return False
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return _is_list_str(node.value)
    if isinstance(node, ast.Subscript):
        container = _call_name(node.value)
        if container in {"Optional", "Annotated"}:
            elements = node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]
            return bool(elements) and _is_list_node(elements[0])
        return container in {"list", "List", "Sequence", "Iterable", "set", "Set"}
    return False


def _is_list_str(annotation: str) -> bool:
    value = annotation.strip().strip("'\"")
    return bool(re.match(r"^(?:list|List|Sequence|Iterable|set|Set)\[", value)) or (
        value.startswith("Optional[") and _is_list_str(value[len("Optional[") : -1])
    )


def _call_name(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _literal_str(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _literal_list(node: ast.AST | None) -> list[str]:
    if isinstance(node, (ast.List, ast.Tuple)):
        return [item.value for item in node.elts if isinstance(item, ast.Constant) and isinstance(item.value, str)]
    return []


def _keyword(call: ast.Call, name: str) -> ast.AST | None:
    for keyword in call.keywords:
        if keyword.arg == name:
            return keyword.value
    return None


def _contains_depends(node: ast.AST | None) -> bool:
    if node is None:
        return False
    for child in ast.walk(node):
        if isinstance(child, ast.Call) and _call_name(child.func) == "Depends":
            return True
    return False


def _location_from_call(call: ast.Call | None) -> ParameterLocation | None:
    if call is None:
        return None
    name = _call_name(call.func)
    mapping = {
        "Path": ParameterLocation.PATH,
        "Query": ParameterLocation.QUERY,
        "Header": ParameterLocation.HEADER,
        "Body": ParameterLocation.BODY,
    }
    return mapping.get(name)


def _location_from_default(default: ast.AST | None) -> ParameterLocation | None:
    if isinstance(default, ast.Call):
        return _location_from_call(default)
    return None


def _location_from_annotation(annotation: ast.AST | None) -> ParameterLocation | None:
    if not isinstance(annotation, ast.Subscript):
        return None
    if _call_name(annotation.value) != "Annotated":
        return None
    elements = annotation.slice.elts if isinstance(annotation.slice, ast.Tuple) else []
    if len(elements) < 2:
        return None
    metadata = elements[1]
    if isinstance(metadata, ast.Call):
        return _location_from_call(metadata)
    return None


def _description_from_default(default: ast.AST | None) -> str | None:
    if isinstance(default, ast.Call):
        description = _keyword(default, "description")
        return _literal_str(description)
    return None


def _join_path(prefix: str, path: str) -> str:
    combined = (prefix.rstrip("/") + "/" + path.lstrip("/")).strip()
    if not combined.startswith("/"):
        combined = "/" + combined
    combined = re.sub(r"/+", "/", combined)
    if combined != "/" and combined.endswith("/"):
        combined = combined[:-1]
    return combined


def _combine_prefixes(*parts: str) -> str:
    result = ""
    for part in parts:
        if not part:
            continue
        result = _join_path(result, part) if result else _join_path("", part)
    return result


@dataclass
class _RouteCandidate:
    method: str
    path: str
    function_name: str
    node: ast.FunctionDef | ast.AsyncFunctionDef
    response_model: str | None
    response_is_list: bool
    summary: str | None
    description: str | None
    source_file: str
    tags: list[str] = field(default_factory=list)


class AstParser:
    """Extract endpoints and Pydantic models from a Python repository."""

    def __init__(self, max_file_size_kb: int = 512) -> None:
        self.max_file_size_kb = max_file_size_kb

    def parse_repo(self, root: str | Path) -> ApiSpec:
        root_path = Path(root).resolve()
        if not root_path.exists() or not root_path.is_dir():
            raise ValueError(f"Source path is not a directory: {root_path}")

        models: dict[str, ModelSpec] = {}
        candidates: list[_RouteCandidate] = []
        warnings: list[str] = []
        files = self._iter_python_files(root_path)
        parsed_files: list[tuple[Path, ast.Module, str]] = []

        for file_path in files:
            try:
                source = file_path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError) as exc:
                warnings.append(f"Cannot read {file_path}: {exc}")
                continue

            if len(source.encode("utf-8")) > self.max_file_size_kb * 1024:
                warnings.append(f"Skipped large file {file_path}")
                continue

            try:
                tree = ast.parse(source, filename=str(file_path))
            except SyntaxError as exc:
                warnings.append(f"Cannot parse {file_path}: {exc.msg} (line {exc.lineno})")
                continue

            relative = str(file_path.relative_to(root_path))
            parsed_files.append((file_path, tree, relative))
            models.update(self._collect_models(tree, relative))

        include_prefixes = self._collect_include_prefixes(parsed_files)
        dependency_aliases = self._collect_dependency_aliases(parsed_files)
        for _file_path, tree, relative in parsed_files:
            prefixes = self._collect_router_prefixes(tree)
            candidates.extend(
                self._collect_routes(tree, prefixes, relative, include_prefixes)
            )

        endpoints = self._build_endpoints(candidates, models, warnings, dependency_aliases)
        if not files:
            warnings.append("No Python files found in the selected directory")
        if not endpoints:
            warnings.append("No FastAPI endpoints found")

        return ApiSpec(endpoints=endpoints, models=models, warnings=warnings)

    def _iter_python_files(self, root: Path) -> list[Path]:
        result: list[Path] = []
        for path in root.rglob("*.py"):
            if any(part in SKIP_DIRS for part in path.parts):
                continue
            result.append(path)
        return sorted(result)

    def _collect_router_prefixes(self, tree: ast.Module) -> dict[str, str]:
        prefixes: dict[str, str] = {}
        for node in ast.walk(tree):
            if not isinstance(node, ast.Assign) or len(node.targets) != 1:
                continue
            target = node.targets[0]
            if not isinstance(target, ast.Name) or not isinstance(node.value, ast.Call):
                continue
            call_name = _call_name(node.value.func)
            if call_name not in {"APIRouter", "FastAPI"}:
                continue
            prefix_node = _keyword(node.value, "prefix")
            prefix = _literal_str(prefix_node) or ""
            prefixes[target.id] = prefix
        return prefixes

    def _collect_include_prefixes(
        self,
        parsed_files: list[tuple[Path, ast.Module, str]],
    ) -> dict[str, str]:
        """Map included router modules to prefixes.

        Supports the common pattern:
            api_router.include_router(users.router, prefix="/users")
        where ``users`` is defined in ``users.py`` and exposes ``router``.
        """
        mapping: dict[str, str] = {}
        for _file_path, tree, relative in parsed_files:
            stem = Path(relative).stem
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                if not isinstance(node.func, ast.Attribute) or node.func.attr != "include_router":
                    continue
                if not node.args:
                    continue
                prefix = _literal_str(_keyword(node, "prefix")) or ""
                target = node.args[0]
                if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name):
                    mapping.setdefault(target.value.id, prefix)
                elif isinstance(target, ast.Name):
                    mapping.setdefault(stem, prefix)
        return mapping

    def _collect_dependency_aliases(
        self,
        parsed_files: list[tuple[Path, ast.Module, str]],
    ) -> set[str]:
        """Collect aliases like SessionDep = Annotated[Session, Depends(get_db)]."""
        aliases: set[str] = set()
        for _file_path, tree, _relative in parsed_files:
            for node in ast.walk(tree):
                if isinstance(node, ast.Assign):
                    if not _contains_depends(node.value):
                        continue
                    for target in node.targets:
                        if isinstance(target, ast.Name):
                            aliases.add(target.id)
                elif isinstance(node, ast.AnnAssign) and node.value is not None:
                    if _contains_depends(node.value) and isinstance(node.target, ast.Name):
                        aliases.add(node.target.id)
        return aliases

    def _collect_models(self, tree: ast.Module, source_file: str) -> dict[str, ModelSpec]:
        models: dict[str, ModelSpec] = {}
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            bases = {_base_type_from_node(base) for base in node.bases}
            if (
                "BaseModel" not in bases
                and "SQLModel" not in bases
                and not any(base.endswith(("BaseModel", "SQLModel")) for base in bases)
            ):
                continue

            fields: list[FieldSpec] = []
            for item in node.body:
                if not isinstance(item, ast.AnnAssign):
                    continue
                if not isinstance(item.target, ast.Name):
                    continue
                annotation = _annotation_to_str(item.annotation)
                default_node = item.value
                default = _annotation_to_str(default_node) if default_node is not None else None
                required = default_node is None or default == "..."
                fields.append(
                    FieldSpec(
                        name=item.target.id,
                        annotation=annotation,
                        required=required,
                        default=default,
                    )
                )

            models[node.name] = ModelSpec(name=node.name, fields=fields, source_file=source_file)
        return models

    def _collect_routes(
        self,
        tree: ast.Module,
        prefixes: dict[str, str],
        source_file: str,
        include_prefixes: dict[str, str] | None = None,
    ) -> list[_RouteCandidate]:
        include_prefixes = include_prefixes or {}
        file_stem = Path(source_file).stem
        candidates: list[_RouteCandidate] = []
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for decorator in node.decorator_list:
                if not isinstance(decorator, ast.Call) or not isinstance(decorator.func, ast.Attribute):
                    continue
                attribute = decorator.func.attr.lower()
                if attribute not in HTTP_METHODS and attribute != "api_route":
                    continue

                owner = decorator.func.value
                explicit_prefix = prefixes.get(owner.id, "") if isinstance(owner, ast.Name) else ""
                include_prefix = ""
                if isinstance(owner, ast.Name) and owner.id == "router":
                    include_prefix = include_prefixes.get(file_stem, "")
                prefix = _combine_prefixes(include_prefix, explicit_prefix)

                path_node = decorator.args[0] if decorator.args else _keyword(decorator, "path")
                path = _literal_str(path_node) or ""
                full_path = _join_path(prefix, path)

                if attribute == "api_route":
                    methods = _literal_list(_keyword(decorator, "methods")) or ["GET"]
                else:
                    methods = [attribute.upper()]

                response_model_node = _keyword(decorator, "response_model")
                response_model = (
                    _base_type_from_str(_annotation_to_str(response_model_node))
                    if response_model_node is not None
                    else None
                )
                response_is_list = _is_list_node(response_model_node)
                summary = _literal_str(_keyword(decorator, "summary"))
                description = _literal_str(_keyword(decorator, "description"))
                tags = _literal_list(_keyword(decorator, "tags"))

                for method in methods:
                    candidates.append(
                        _RouteCandidate(
                            method=method.upper(),
                            path=full_path,
                            function_name=node.name,
                            node=node,
                            response_model=response_model,
                            response_is_list=response_is_list,
                            summary=summary,
                            description=description,
                            source_file=source_file,
                            tags=tags,
                        )
                    )

                # A function may have several route decorators; still inspect all.
        return candidates

    def _build_endpoints(
        self,
        candidates: list[_RouteCandidate],
        models: dict[str, ModelSpec],
        warnings: list[str],
        dependency_aliases: set[str],
    ) -> list[EndpointSpec]:
        endpoints: list[EndpointSpec] = []
        seen: set[str] = set()

        for candidate in candidates:
            endpoint_id = f"{candidate.method} {candidate.path}"
            if endpoint_id in seen:
                warnings.append(f"Duplicate endpoint skipped: {endpoint_id}")
                continue
            seen.add(endpoint_id)

            parameters, request_model = self._extract_parameters(
                candidate, models, warnings, dependency_aliases
            )
            response_model = candidate.response_model
            response_is_list = candidate.response_is_list
            if not response_model:
                returns = candidate.node.returns
                if returns is not None:
                    base = _base_type_from_node(returns)
                    if base not in {"None", "Any"}:
                        response_model = base
                        response_is_list = _is_list_node(returns)
            if response_model in {"None", "Any"}:
                response_model = None
                response_is_list = False

            docstring = ast.get_docstring(candidate.node)
            description = candidate.description or docstring
            summary = candidate.summary or (docstring.splitlines()[0].strip() if docstring else None)

            endpoints.append(
                EndpointSpec(
                    id=endpoint_id,
                    method=candidate.method,
                    path=candidate.path,
                    function_name=candidate.function_name,
                    summary=summary,
                    description=description,
                    parameters=parameters,
                    request_model=request_model,
                    response_model=response_model,
                    response_is_list=response_is_list,
                    tags=candidate.tags,
                    source_file=candidate.source_file,
                    lineno=getattr(candidate.node, "lineno", 0),
                )
            )

        endpoints.sort(key=lambda item: (item.path, item.method))
        return endpoints

    def _extract_parameters(
        self,
        candidate: _RouteCandidate,
        models: dict[str, ModelSpec],
        warnings: list[str],
        dependency_aliases: set[str],
    ) -> tuple[list[ParameterSpec], str | None]:
        node = candidate.node
        positional = list(node.args.args)
        defaults = list(node.args.defaults)
        offset = len(positional) - len(defaults)
        default_by_name: dict[str, ast.AST | None] = {}
        for index, arg in enumerate(positional):
            default_by_name[arg.arg] = defaults[index - offset] if index >= offset else None
        for arg, default in zip(node.args.kwonlyargs, node.args.kw_defaults):
            default_by_name[arg.arg] = default

        parameters: list[ParameterSpec] = []
        request_model: str | None = None

        for arg in positional + list(node.args.kwonlyargs):
            name = arg.arg
            if name in {"self", "cls"}:
                continue

            annotation = _annotation_to_str(arg.annotation)
            base_type = _base_type_from_node(arg.annotation)
            default = default_by_name.get(name)

            if base_type in SKIP_PARAMETER_TYPES:
                continue

            if (
                _contains_depends(default)
                or _contains_depends(arg.annotation)
                or base_type in dependency_aliases
                or name in DEPENDENCY_PARAMETER_NAMES
                or base_type in DEPENDENCY_TYPE_NAMES
                or base_type.endswith("Dep")
            ):
                continue

            location = _location_from_annotation(arg.annotation)
            if location is None:
                location = _location_from_default(default)
            if location is None:
                if re.search(rf"\{{{re.escape(name)}\}}", candidate.path):
                    location = ParameterLocation.PATH
                elif base_type in models:
                    location = ParameterLocation.BODY
                else:
                    location = ParameterLocation.QUERY

            if location == ParameterLocation.BODY:
                if request_model is None:
                    request_model = base_type
                else:
                    warnings.append(
                        f"Multiple body models in {candidate.method} {candidate.path}; using {request_model}"
                    )
                continue

            default_text = _annotation_to_str(default) if default is not None else None
            required = location == ParameterLocation.PATH or default is None or default_text == "..."
            parameters.append(
                ParameterSpec(
                    name=name,
                    annotation=annotation,
                    location=location,
                    required=required,
                    default=default_text,
                    description=_description_from_default(default),
                )
            )

        return parameters, request_model
