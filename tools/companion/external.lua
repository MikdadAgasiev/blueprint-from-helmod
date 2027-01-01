local M={}
local snapshot=require('snapshot')
-- Factorio synchronizes UDP events. Accept packets only from the active peer.
local function endpoint(j)
 if game.is_multiplayer() then return j.external.peer end
 return nil
end
local function receive(e)
 local j=storage.bfh_generation
 local a=j and j.external
 if not a or e.source_port~=41561 or (game.is_multiplayer() and e.player_index~=a.peer) then return end
 local s=e.payload
 if not a.token then
  local h=a.hello..':'
  if s:sub(1,#h)==h and #s==#h+32 and s:sub(#h+1):match('^%x+$') then a.token=s:sub(#h+1) end
 elseif s:sub(1,33)==a.token..':' then
  a.last=game.tick
  if s:sub(34)=='error' then a.failed=true;return end
  local i,n,part=s:match('^%x+:(%d+):(%d+):([%w+/=]+)$')
  if i and a.parts and not a.ready and tonumber(i)<=tonumber(n) and tonumber(i)==a.index and tonumber(n)<=1024 and #part<=48000 then
   a.parts[a.index]=part;a.index=a.index+1;a.sent=nil
   if tonumber(i)==tonumber(n) then a.ready=true end
  end
 end
end
script.on_event(defines.events.on_udp_packet_received,receive)
local function step(j,p)
 local a=j.external
 if a.failed or game.tick-a.last>(a.token and 600 or 60) or game.tick-a.start>18000 then error('worker unavailable') end
 if a.ready then
  local result=helpers.json_to_table(helpers.decode_string(table.concat(a.parts)))
  assert(type(result.entities)=="table" and type(result.interface)=="table" and type(result.issues)=="table")
  assert(#result.entities>0 and #result.issues==0 and (j.settings.link_mode=="independent" or result.issues.layout_search.failures==0))
  if game.is_multiplayer() then
   for _,entity in ipairs(result.entities) do
    assert(type(entity.name)=="string" and prototypes.entity[entity.name])
    local pos=entity.position
    assert(math.abs(pos.x)<1000000 and math.abs(pos.y)<1000000)
   end
  end
  j.completed=result;j.cache=nil;j.external=nil
  log('BFH worker received '..#result.entities..' in '..(game.tick-a.start)..' ticks')
  return true
 end
 if a.token and not a.parts then
  log('BFH worker snapshot start peer='..tostring(a.peer))
  local data={token=a.token,job={recipes=j.recipes,settings=j.settings},catalog=snapshot(p.force,game.get_surface(j.settings.resolved_surface_index),j.settings,j.recipes)}
  helpers.write_file('bfh-request.json',helpers.table_to_json(data),false,endpoint(j))
  log('BFH worker snapshot ready')
  a.parts={};a.index=1
  p.print('BFH Worker: '..#j.recipes)
 end
 if not a.sent or game.tick-a.sent>=8 then
  helpers.send_udp(41561,a.token and (a.token..':'..a.index) or a.hello,endpoint(j))
  a.sent=game.tick
 end
 helpers.recv_udp(endpoint(j))
 return true
end
function M.cancel(j)
 local a=j and j.external
 if a and a.token then
  for i=1,3 do pcall(helpers.send_udp,41561,a.token..':cancel',endpoint(j)) end
 end
end
function M.advance(j)
 if j.external_done or not j.cache or j.completed then return false end
 local p=game.get_player(j.player_index)
 local s=j.settings
 if not p or not p.valid or not p.connected then M.cancel(j);j.external=nil;j.external_done=true;return false end
 if not j.external then
  j.external_done=true
  local surface=game.get_surface(s.resolved_surface_index)
  if game.tick-j.started_tick>2 or not surface or (s.link_mode~='direct' and s.link_mode~='independent') then return false end
  j.external_done=nil
  j.external={peer=p.index,hello='BFH171:H:'..game.tick..'-'..p.index,start=game.tick,last=game.tick}
 end
 local ok,value=pcall(step,j,p)
 if ok then return value end
 M.cancel(j)
 log('BFH worker fallback '..tostring(value))
 if j.external.token and j.external.peer~=0 and game.is_multiplayer() then p.print('BFH Worker → Host') elseif j.external.token then p.print('BFH Worker → Factorio') end
 if game.is_multiplayer() and j.external.peer~=0 then
  j.external={peer=0,hello='BFH171:H:'..game.tick..'-0',start=game.tick,last=game.tick}
  log('BFH worker trying server')
  return true
 end
 j.external=nil;j.external_done=true
 return false
end
local choices={0,1,2,4,6,8,12,16}
function M.thread_row(parent,current)
 local row=parent.add{type='flow',direction='horizontal'}
 row.add{type='label',caption={'bfh.worker-threads'}}.style.width=140
 local labels,index={},1
 for i,n in ipairs(choices) do
  labels[i]=n==0 and {'bfh.worker-auto'} or tostring(n)
  if current==n then index=i end
 end
 local dd=row.add{type='drop-down',name='bfh_worker_threads',items=labels,selected_index=index,tooltip={'bfh.worker-threads-help'}}
 dd.style.width=300
end
function M.save_threads(dd,s)
 if dd then s.worker_threads=choices[dd.selected_index] or 0 end
end
return M
