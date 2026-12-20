from kixit.core.recipe import Recipe
from kixit.recipes.python_lib.recipe import PythonLib

RECIPES: dict[str, Recipe] = {r.name: r for r in (PythonLib(),)}
