"""One caller after feedback, old authorised native span before offer.
No wait is skipped at a release lower bound and no sensor can cross the join.
"""
from receipted import *
@contextmanager
def inline_actor():
    base=span.generate
    def generate():
        src=base()
        assert src.count('struct Lane {')==1 and '#include "native_port.cpp"' in src
        impl=Path('native_inline.cpp').read_text()
        return src[:src.index('struct Lane {')]+impl
    with patch.object(span,'generate',generate):yield
class One(Certified):
    collect_after_offer=False
    def pull(self):pass
def test():
    require(not extra_cores(),'NO_SPARE')
    with coalesce(),packet_scope(),inline_actor():
        fast_trial(One,Accepted,share_robot)
if __name__=='__main__':test()
