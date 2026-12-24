"""Numerically scoped acceleration of native controller and packet certificates."""
import numpy as np
from functools import lru_cache

def install():
    import native_observer,native_vectors,native_geometry
    import tick42
    tick42.install()
    native_vectors.install(expanded=True)
    native_observer.install()
    native_geometry.install()
    import native_bool_reductions
    native_bool_reductions.install(expanded=True)

