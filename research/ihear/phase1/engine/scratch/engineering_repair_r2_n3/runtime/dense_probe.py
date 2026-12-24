import numpy as np

def recorder(plant,wall):
    # 30 s TASK plus the initial boundary. Grow only on an exceptional overrun.
    blocks=[np.empty((120002,14))]
    count=0
    def sample():
        nonlocal count
        block,index=divmod(count,len(blocks[0]))
        if block==len(blocks):
            blocks.append(np.empty_like(blocks[0]))
        row=blocks[block][index]
        row[0]=plant.data.time
        row[1:7]=plant._interface_value.human_wrench_world
        row[7:9]=plant.data.qpos[plant.human_qpos_indices]
        row[9:11]=plant.data.qvel[plant.human_dof_indices]
        row[11:13]=plant.data.qacc[plant.human_dof_indices]
        row[13]=wall.active_receipt_index
        count+=1
    def result():
        return blocks[0][:count] if len(blocks)==1 else np.concatenate(blocks)[:count]
    return sample,result
