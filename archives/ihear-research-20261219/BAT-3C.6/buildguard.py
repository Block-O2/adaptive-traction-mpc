from pathlib import Path
src=Path('build6.py').read_text().replace("bat6","guard6").replace("fused.cpp","guard6.cpp").replace('build.json','guard_build.json')
src=src.replace('guard6.vec(x,3)','guard6.same(())').replace('np.array_equal(z,x)','z and not guard6.same((None,))')
exec(compile(src,'<for-guard6>','exec'))
