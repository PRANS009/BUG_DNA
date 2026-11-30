import ast

from app.scanner.schemas import (
    ArgumentInfo,
    CallInfo,
    ClassInfo,
    FileScanResult,
    FunctionInfo,
    ImportInfo,
)


def expression(node):
    """Render syntax without evaluating it. Bound disclosure and expression expansion."""
    if node is None:
        return None
    return ast.unparse(node)[:512]


def location(node):
    return {
        "line": node.lineno,
        "end_line": node.end_lineno,
        "column": node.col_offset,
        "end_column": node.end_col_offset,
    }


def arguments(args):
    positional = args.posonlyargs + args.args
    defaults = [None] * (len(positional) - len(args.defaults)) + list(args.defaults)

    def info(arg, kind, default=None):
        return ArgumentInfo(
            name=arg.arg,
            kind=kind,
            default=expression(default),
            annotation=expression(arg.annotation),
        )

    result = [
        info(
            arg,
            "positional_only" if i < len(args.posonlyargs) else "positional",
            defaults[i],
        )
        for i, arg in enumerate(positional)
    ]
    if args.vararg:
        result.append(info(args.vararg, "var_positional"))
    result.extend(
        info(arg, "keyword_only", value)
        for arg, value in zip(args.kwonlyargs, args.kw_defaults)
    )
    if args.kwarg:
        result.append(info(args.kwarg, "var_keyword"))
    return result


class Analyzer(ast.NodeVisitor):
    """Extract each definition, import and syntactic call once in lexical context."""

    def __init__(self, result: FileScanResult):
        self.result = result
        self.scope = []

    @property
    def enclosing(self):
        return self.scope[-1].qualified_name if self.scope else None

    def symbol(self, node):
        return dict(
            **location(node),
            name=node.name,
            qualified_name=".".join(filter(None, [self.enclosing, node.name])),
            enclosing=self.enclosing,
            decorators=[expression(item) for item in node.decorator_list],
        )

    def visit_definition(self, node, info):
        # Defaults, annotations, bases and decorator expressions are outside the definition's body.
        for field, value in ast.iter_fields(node):
            if field == "body":
                continue
            for child in value if isinstance(value, list) else [value]:
                if isinstance(child, ast.AST):
                    self.visit(child)
        self.scope.append(info)
        for child in node.body:
            self.visit(child)
        self.scope.pop()

    def visit_FunctionDef(self, node):
        parent = self.scope[-1] if self.scope else None
        info = FunctionInfo(
            **self.symbol(node),
            arguments=arguments(node.args),
            return_annotation=expression(node.returns),
            is_async=isinstance(node, ast.AsyncFunctionDef),
            is_method=isinstance(parent, ClassInfo),
            is_nested=isinstance(parent, FunctionInfo),
        )
        if info.is_method:
            parent.methods.append(info.qualified_name)
        if info.is_nested:
            parent.nested_functions.append(info.qualified_name)
        self.result.functions.append(info)
        self.visit_definition(node, info)

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, node):
        info = ClassInfo(
            **self.symbol(node), bases=[expression(base) for base in node.bases]
        )
        if self.scope and isinstance(self.scope[-1], ClassInfo):
            self.scope[-1].nested_classes.append(info.qualified_name)
        self.result.classes.append(info)
        self.visit_definition(node, info)

    def visit_Import(self, node):
        aliases = [(item.name, item.asname) for item in node.names]
        self.result.imports.append(
            ImportInfo(
                **location(node),
                kind="from" if isinstance(node, ast.ImportFrom) else "import",
                module=getattr(node, "module", None),
                level=getattr(node, "level", 0),
                symbols=dict(aliases),
                aliases=aliases,
                enclosing=self.enclosing,
            )
        )

    visit_ImportFrom = visit_Import

    def visit_Call(self, node):
        expr = (
            expression(node.func)
            if isinstance(node.func, (ast.Name, ast.Attribute))
            else None
        )
        self.result.calls.append(
            CallInfo(
                **location(node),
                expression=expr,
                expression_type=type(node.func).__name__,
                enclosing=self.enclosing,
            )
        )
        self.generic_visit(node)
