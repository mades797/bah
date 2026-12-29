"""
Build script compiling the BAH modules to C extensions with Cython

The project metadata is in pyproject.toml.
"""
from pathlib import Path

from Cython.Build import cythonize
from Cython.Compiler import Options
from setuptools import Extension, setup

# Look builtins up at call time, as in regular Python. Otherwise they are bound at import and
# patching them in the tests (e.g. `builtins.open`) has no effect.
Options.cache_builtins = False

# `bah` has no __init__.py, so the fully qualified module names must be given explicitly
extensions = [
    Extension(f'bah.{path.stem}', [path.as_posix()])
    for path in sorted(Path('src/bah').glob('*.py'))
]

setup(
    ext_modules=cythonize(
        extensions,
        build_dir='build/cython',
        compiler_directives={
            'language_level': '3',
            # Keep type hints as plain hints, as in regular Python, rather than enforced C types
            'annotation_typing': False,
        },
    ),
)
