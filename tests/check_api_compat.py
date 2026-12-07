# -*- coding: utf-8 -*-
"""Compare two SWIG-generated rescle.py modules and fail if the newer one
removes a public class, method or function, or changes its parameters.
Additions are allowed.

usage: python check_api_compat.py OLD/rescle.py NEW/rescle.py
"""
import ast
import sys


def api(path):
    with open(path) as f:
        tree = ast.parse(f.read(), path)
    result = {}
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and not node.name.startswith('_'):
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and (
                        not item.name.startswith('_') or item.name == '__init__'):
                    result['%s.%s' % (node.name, item.name)] = [a.arg for a in item.args.args]
        elif isinstance(node, ast.FunctionDef) and not node.name.startswith('_'):
            result[node.name] = [a.arg for a in node.args.args]
    return result


def main(old_path, new_path):
    old, new = api(old_path), api(new_path)
    problems = []
    for name, params in sorted(old.items()):
        if name not in new:
            problems.append('removed: %s(%s)' % (name, ', '.join(params)))
        elif new[name] != params:
            problems.append('changed: %s(%s) -> (%s)' % (
                name, ', '.join(params), ', '.join(new[name])))
    for name in sorted(set(new) - set(old)):
        print('added: %s(%s)' % (name, ', '.join(new[name])))
    for p in problems:
        print(p)
    print('%d public names checked, %d incompatible' % (len(old), len(problems)))
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main(*sys.argv[1:3]))
