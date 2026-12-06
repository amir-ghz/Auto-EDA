# Reusable PRE_GLOBAL_ROUTE_TCL / FASTROUTE_TCL hook for M6-capped leaf blocks (Hard Rules 1 & 13).
set_global_routing_layer_adjustment metal2-metal3 0.20
set_global_routing_layer_adjustment metal4-metal6 0.10
set_routing_layers -clock metal4-metal6 -signal metal2-metal6
