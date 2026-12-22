; U1 photo reference: empty plate, head at the safe point (200,267), bed 19 mm below the nozzle. No heating.
G90
M83
G28
G1 Z25 F1500
G1 X200 Y267 F6000
G1 Z19 F600
M400
RESPOND MSG="U1 photo reference pose"
G4 P20000
