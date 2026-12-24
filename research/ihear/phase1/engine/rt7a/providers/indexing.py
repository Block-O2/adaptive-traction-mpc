"""Single-owner, synchronous Scientific accessors. Never used in production."""
def outcome(life,req):
    i=req.request_id
    with life._lock:
        if (type(i) is not int or i<0 or i>=len(life._events) or
            len(life._events)!=len(life._requests) or life._requests[i] is not req):
            raise RuntimeError('REQUEST_IDENTITY')
        value=life._events[i]['outcome']
        if type(value) is not str: raise RuntimeError('OUTCOME_TYPE')
        return value

def receipt_position(wall,receipt):
    i=receipt.get('receipt_index')
    rows=wall.applied_commands
    if type(i) is not int or i<0 or i!=len(rows)-1 or rows[i] is not receipt:
        raise RuntimeError('RECEIPT_IDENTITY')
    return i
