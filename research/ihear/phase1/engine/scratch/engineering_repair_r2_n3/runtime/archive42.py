"""Replace only the post-episode journal sink; checksum the uncompressed stream."""
import ast,gzip,hashlib,inspect
def compressed(path,text):
    dest=path.with_suffix('.json.gz')
    tmp=dest.with_suffix('.part')
    h=hashlib.sha256()
    with gzip.open(tmp,'wb',compresslevel=3) as f:
        for i in range(0,len(text),1<<20):
            block=text[i:i+(1<<20)].encode()
            f.write(block);h.update(block)
    check=hashlib.sha256()
    with gzip.open(tmp,'rb') as f:
        for block in iter(lambda:f.read(1<<20),b''):check.update(block)
    if h.digest()!=check.digest():raise IOError('archive checksum')
    tmp.replace(dest)
def install(rt):
    original=rt.persist_runtime_artifacts
    tree=ast.parse(inspect.getsource(original))
    leaf=tree.body[0].body[-1].value
    assert leaf.func.attr=='write_text' and 'runtime_artifacts.json' in ast.unparse(leaf.func.value)
    leaf.args.insert(0,leaf.func.value)
    leaf.func=ast.Name(id='compressed',ctx=ast.Load())
    scope=dict(original.__globals__,compressed=compressed)
    exec(compile(ast.fix_missing_locations(tree),'<post-episode-gzip>','exec'),scope)
    rt.persist_runtime_artifacts=scope[original.__name__]
