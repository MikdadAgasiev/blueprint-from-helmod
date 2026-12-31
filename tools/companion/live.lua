do
local old=script.get_event_handler(defines.events.on_tick)
local start,at,second
script.on_event(defines.events.on_tick,function(e)
 local p=game.connected_players[1]
 if not p then return end
 if p.controller_type==defines.controllers.cutscene then p.exit_cutscene();return end
 if not start then start=game.tick;log('WORKTEST baseline')end
 local t=game.tick-start
 if t==300 then
 --SPACE
 build_gui(p)
 local frame=p.gui.screen[GUI_NAME]
 local choice=get_dd(frame,'bfh_worker_threads')
 if not choice then log('WORKTEST missing selector');return end
 local config=get_settings(p.index)
 for i,n in ipairs({0,1,2,4,6,8,12,16}) do
  choice.selected_index=i
  save_settings_from_gui(p,config)
  if config.worker_threads~=n then log('WORKTEST invalid selector');return end
 end
 choice.selected_index=4;save_settings_from_gui(p,config)
 data.settings.worker_threads=config.worker_threads
 log('WORKTEST selector '..config.worker_threads)
 destroy_gui(p)
 data.settings.layout_search='normal'
 data.settings.target_surface_index=6
 log('WORKTEST orbit')
 generate_blueprint(p,data.recipes,data.settings)
 end
 if t==second then
 --DATA
 storage.bfh_generation={player_index=p.index,recipes=data.recipes,settings=data.settings,cache={},started_tick=game.tick,last_notice=game.tick}
 log('WORKTEST start')
 end
 if t%300==0 then log('WORKTEST '..t) end
 old(e)
 if t>=300 and not storage.bfh_generation and p.cursor_stack.valid_for_read and p.cursor_stack.is_blueprint then
  if not second then
   log('WORKTEST space result '..#p.cursor_stack.get_blueprint_entities())
   helpers.write_file('worker-orbit.txt',p.cursor_stack.export_stack(),false)
   p.cursor_stack.clear()
   second=t+30
   return
  end
  log('WORKTEST cursor '..(t-second))
  helpers.write_file('worker170.txt',p.cursor_stack.export_stack(),false)
  log('WORKTEST saved')
  script.on_event(defines.events.on_tick,old)
 end
end)
end
