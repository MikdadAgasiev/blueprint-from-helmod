do
local old=script.get_event_handler(defines.events.on_tick)
script.on_event(defines.events.on_tick,function(e)
 local p=game.connected_players[1]
 if not p then return end
 if p.controller_type==defines.controllers.cutscene then p.exit_cutscene();return end
 storage.mpstart=storage.mpstart or game.tick
 local t=game.tick-storage.mpstart
 if t==90 or t==900 then storage.mpdone=nil;p.cursor_stack.clear()
  p.force.research_all_technologies()
  local s=get_settings(p.index)
  s.link_mode='direct'
  local r={name='iron-gear-wheel',class='Recipe',count=2,base_time=1,factory={name='assembling-machine-2',count=1.34,modules={},effects={}},beacons={},ingredients={{name='iron-plate',type='item',count=4,amount=2,quality='normal'}},products={{name='iron-gear-wheel',type='item',count=2,amount=1,quality='normal'}}}
  log('MPTEST begin '..p.index)
  generate_blueprint(p,{r},s)
 end
 old(e)
 if t>90 and not storage.bfh_generation and not storage.mpdone then
  storage.mpdone=true
  log('MPTEST result '..tostring(p.cursor_stack.valid_for_read and p.cursor_stack.is_blueprint and #p.cursor_stack.get_blueprint_entities()))
 end
end)
end
