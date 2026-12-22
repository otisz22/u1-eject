; U1 park: the state after a finished print (bed 200 mm below the nozzle, motors off). The printer needs it for its own clean-bed check.
; Only for an EMPTY plate: homing Z brings the bed up to the head.
G28
G90
G1 Z200 F1500
M400
M84
