import numpy as np
def assert_chain(fast,actual):
    assert np.array_equal(fast['actual'],actual)
    assert np.all(fast['steps']==20)
    assert np.all(fast['mode']=='TRACK')
    assert np.allclose(fast['time'][1:]-fast['time'][:-1],.005,atol=1e-10,rtol=0.)
    good=fast['gate']=='accepted'
    assert np.all(fast['postbox'][good]) and np.all(fast['postgap'][good])
    assert np.all(fast['geometric_margin'][good]>=0) and np.all(fast['tracking_margin'][good]>=0)
    assert np.array_equal(fast['actual'][good],fast['proposed6'][good])
    assert np.all(fast['filter_status'][good]=='SAFE_UNCHANGED')
    assert np.all(fast['executed'][~good]==0.)
    assert np.array_equal(fast['fused'],fast['actual_general'])
    assert np.array_equal(fast['applied_index'],np.arange(len(good))//2)
