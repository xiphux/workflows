"""Works out which locked packages reach what a project ships.

Development tools are left out by walking the lockfile from the project's
runtime dependencies. Platform markers are ignored, so a package only one
platform installs counts as shipped.
"""

import re
import tomllib
from collections.abc import Callable, Iterable
from dataclasses import dataclass

Package = tuple[str, str]


@dataclass(frozen=True)
class Lockfile:
    path: str
    # The ecosystem's name in the OSV database
    ecosystem: str
    # (lockfile text, manifest text, bundled names) -> packages. A bundled name
    # it lacks is ignored: the release may predate that dependency.
    shipped: Callable[[str, str, list[str]], set[Package]]
    # (lockfile text, manifest text) -> names of the project's own dependencies
    declared: Callable[[str, str], set[str]]
    manifest: str


def _walk[Node](roots: Iterable[Node], children: Callable[[Node], Iterable[Node]]) -> set[Node]:
    seen: set[Node] = set()
    pending = list(roots)
    while pending:
        node = pending.pop()
        if node not in seen:
            seen.add(node)
            pending.extend(children(node))
    return seen


def cargo_shipped(lock: str, manifest: str, bundled: list[str]) -> set[Package]:
    project = tomllib.loads(manifest)
    if "package" not in project:
        raise ValueError("Cargo.toml has no [package]: workspaces are not supported")
    by_name: dict[str, dict[str, dict]] = {}
    for package in tomllib.loads(lock)["package"]:
        by_name.setdefault(package["name"], {})[package["version"]] = package

    def resolve(dependency: str) -> Package:
        # "name", or "name version" where the lock holds several versions
        name, *rest = dependency.split()
        return name, rest[0] if rest else next(iter(by_name[name]))

    def children(package: Package) -> list[Package]:
        entry = by_name[package[0]][package[1]]
        return [resolve(dependency) for dependency in entry.get("dependencies", [])]

    tables = [project, *project.get("target", {}).values()]
    runtime = {
        spec.get("package", name) if isinstance(spec, dict) else name
        for table in tables
        for kind in ("dependencies", "build-dependencies")
        for name, spec in table.get(kind, {}).items()
    } | set(bundled)
    root = resolve(project["package"]["name"])
    return _walk([child for child in children(root) if child[0] in runtime], children)


def cargo_declared(lock: str, manifest: str) -> set[str]:
    name = tomllib.loads(manifest)["package"]["name"]
    return {
        dependency.split()[0]
        for package in tomllib.loads(lock)["package"]
        if package["name"] == name and "source" not in package
        for dependency in package.get("dependencies", [])
    }


def _uv_root(packages: list[dict]) -> dict:
    roots = [
        package
        for package in packages
        if "." in (package["source"].get("editable"), package["source"].get("virtual"))
    ]
    if len(roots) != 1:
        raise ValueError("uv.lock does not have exactly one project at its root")
    return roots[0]


def uv_shipped(lock: str, manifest: str, bundled: list[str]) -> set[Package]:
    packages = tomllib.loads(lock)["package"]
    by_name: dict[str, dict[str, dict]] = {}
    for package in packages:
        by_name.setdefault(package["name"], {})[package.get("version", "")] = package

    # A node is a package with one of its extras, or "" for the package alone.
    def nodes(dependencies: list[dict]) -> list[tuple[str, str, str]]:
        return [
            (dependency["name"], version, extra)
            for dependency in dependencies
            for version in (
                [dependency["version"]] if "version" in dependency else by_name[dependency["name"]]
            )
            for extra in ["", *dependency.get("extra", [])]
        ]

    def children(node: tuple[str, str, str]) -> list[tuple[str, str, str]]:
        name, version, extra = node
        package = by_name[name][version]
        if extra:
            return nodes(package.get("optional-dependencies", {}).get(extra, []))
        return nodes(package.get("dependencies", []))

    root = _uv_root(packages)
    development = [
        dependency
        for group in root.get("dev-dependencies", {}).values()
        for dependency in group
        if dependency["name"] in bundled
    ]
    found = _walk(nodes(root.get("dependencies", []) + development), children)
    return {(name, version) for name, version, _ in found}


def uv_declared(lock: str, manifest: str) -> set[str]:
    root = _uv_root(tomllib.loads(lock)["package"])
    groups = [root.get("dependencies", []), *root.get("dev-dependencies", {}).values()]
    return {dependency["name"] for group in groups for dependency in group}


def _parse_yaml_maps(text: str) -> dict:
    """Parse the YAML subset pnpm writes: nested block maps with scalar leaves.

    Nothing that says how packages depend on each other uses a list or a flow
    collection. A flow collection is kept as opaque text, and a block list is
    not read: the later lines of an item can appear as keys of the map above.
    """
    # A key over 1024 characters is written "? key", its value below after ": ".
    text = re.sub(r"^( *)\? (.*)\n\1: ", r"\1\2:\n\1  ", text, flags=re.M)
    root: dict = {}
    # (indent, map) for each block the current line may belong to
    stack: list[tuple[int, dict]] = [(-1, root)]
    entry = re.compile(r"""^( *)(?:'((?:[^']|'')+)'|"([^"]+)"|([^\s'"#-].*?)):(?: (.*))?$""")
    for line in text.splitlines():
        match = entry.match(line)
        if not match:
            continue
        indent = len(match[1])
        key = (match[2] or match[3] or match[4]).replace("''", "'")
        value = (match[5] or "").strip()
        while stack[-1][0] >= indent:
            stack.pop()
        parent = stack[-1][1]
        if value in ("", "{}"):
            parent[key] = {}
            stack.append((indent, parent[key]))
        else:
            parent[key] = value.strip("'\"")
    return root


def _pnpm_lock(lock: str) -> dict:
    # pnpm writes its own dependencies as a first document, the project's last.
    data = _parse_yaml_maps(re.split(r"^---$", lock, flags=re.M)[-1])
    if not str(data.get("lockfileVersion", "")).startswith("9."):
        raise ValueError(f"unsupported pnpm lockfile version: {data.get('lockfileVersion')}")
    return data


def pnpm_shipped(lock: str, manifest: str, bundled: list[str]) -> set[Package]:
    """The packages installed for the runtime dependencies, and the bundled code.

    The peer dependencies of a bundled package, and of what it brings in, count
    only if they are bundled too or the project does not declare them itself.
    Otherwise they are the project's build tools: a framework has its compiler
    and bundler as peers.
    """
    data = _pnpm_lock(lock)
    snapshots = data.get("snapshots", {})
    project = data["importers"]["."]
    development = project.get("devDependencies", {})
    tools = development.keys() - set(bundled)

    def resolve(name: str, version: str) -> str:
        if version.startswith("link:"):
            raise ValueError(f"{name} is a workspace package: pnpm workspaces are not supported")
        # An aliased dependency's version is the whole key of its real package.
        key = f"{name}@{version}"
        key = key if key in snapshots else version
        if key not in snapshots:
            raise ValueError(f"pnpm-lock.yaml has no snapshot for {name}@{version}")
        return key

    def installed(key: str, skipped: Iterable[str] = ()) -> list[str]:
        entry = snapshots[key]
        edges = {**entry.get("dependencies", {}), **entry.get("optionalDependencies", {})}
        return [resolve(name, version) for name, version in edges.items() if name not in skipped]

    def inlined(key: str) -> list[str]:
        # A snapshot does not tell peers from other dependencies.
        package = data.get("packages", {}).get(key.split("(", 1)[0], {})
        return installed(key, tools & package.get("peerDependencies", {}).keys())

    runtime = {
        **project.get("dependencies", {}),
        **project.get("optionalDependencies", {}),
    }
    inlines = {name: development[name] for name in bundled if name in development}
    if not runtime and not inlines and len(data["importers"]) > 1:
        raise ValueError("the root ships nothing itself: pnpm workspaces are not supported")

    def roots(dependencies: dict[str, dict]) -> list[str]:
        return [resolve(name, spec["version"]) for name, spec in dependencies.items()]

    shipped = set()
    # Two walks, because a tool that a runtime dependency needs is installed.
    for key in _walk(roots(runtime), installed) | _walk(roots(inlines), inlined):
        # A scope starts with "@", and a git dependency's URL may hold another.
        at = key.index("@", 1)
        shipped.add((key[:at], key[at + 1 :].split("(", 1)[0]))
    return shipped


def pnpm_declared(lock: str, manifest: str) -> set[str]:
    project = _pnpm_lock(lock)["importers"]["."]
    kinds = ("dependencies", "optionalDependencies", "devDependencies")
    return {name for kind in kinds for name in project.get(kind, {})}


LOCKFILES = [
    Lockfile("Cargo.lock", "crates.io", cargo_shipped, cargo_declared, "Cargo.toml"),
    Lockfile("uv.lock", "PyPI", uv_shipped, uv_declared, "pyproject.toml"),
    Lockfile("pnpm-lock.yaml", "npm", pnpm_shipped, pnpm_declared, "package.json"),
]
