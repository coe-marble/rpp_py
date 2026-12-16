from setuptools import setup

distribution = setup()

# colcon reads dry-run metadata using ast.literal_eval().
if distribution.script_args == ["--dry-run"]:
    distribution.python_requires = str(distribution.python_requires)
    distribution.metadata.python_requires = str(distribution.metadata.python_requires)
