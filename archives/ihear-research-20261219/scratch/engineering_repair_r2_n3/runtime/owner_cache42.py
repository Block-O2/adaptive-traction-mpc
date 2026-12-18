"""Single-owner cache of the current sensor update; no measurements cross an epoch."""
from dataclasses import replace
def install(rt,model):
    observer=rt['observer']
    update=observer.update
    saved=[]
    def observe(m,human_model,*,human_model_version):
        result=update(m,human_model,human_model_version=human_model_version)
        if human_model is model:
            saved[:]=[(m,*result)]
        return result
    observer.update=observe
    def current(m,human_model,version):
        if saved and saved[0][0] is m and human_model is model and observer is rt['observer']:
            _,obs,interface=saved[0]
            return replace(obs,human_model_version=version),interface
        return observe(m,human_model,human_model_version=version)
    return current
