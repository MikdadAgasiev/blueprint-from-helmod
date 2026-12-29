-- Production footprints are not transit space, including their empty interior.
local M={}
local work=require('generation_work')
local vectors={[0]={0,-1},[4]={1,0},[8]={0,1},[12]={-1,0}}
local function key(x,y)return x..','..y end
-- Perimeter collectors are added after the production templates. They remain
-- routable logistics outside the protected production footprint.
-- Metadata may expose one port through several indexes. Move each table once.
function M.translate(t,dx,dy,seen)
 seen=seen or {};if seen[t]then return end;seen[t]=true
 for k,v in pairs(t)do
  if type(v)=='table' and k~='recipe_node'then M.translate(v,dx,dy,seen)
  elseif type(v)=='number'then
   if k=='x' or k=='offset_x'then t[k]=v+dx end
   if k=='y' or k=='y_top' or k=='y_bot' or k=='offset_y'then t[k]=v+dy end
  end
 end
end
function M.freeze(entities,blocks)
 for _,b in ipairs(blocks) do b.route_entity_ids={}
  for i=b.entity_first,b.entity_last do b.route_entity_ids[entities[i].entity_number]=true end
 end
end
function M.capture(entities,blocks)
 for _,b in ipairs(blocks) do if b.entity_first and b.entity_last then
  local left,top,right,bottom=math.huge,math.huge,-math.huge,-math.huge
  local ml,mt,mr,mb=math.huge,math.huge,-math.huge,-math.huge
  for i=b.entity_first,b.entity_last do local e=entities[i];if not b.route_entity_ids or b.route_entity_ids[e.entity_number] then local p=prototypes.entity[e.name];local w,h=p.tile_width,p.tile_height
   if (e.direction or 0)%8==4 then w,h=h,w end
   if e.recipe or p.type=='furnace' then ml=math.min(ml,math.floor(e.position.x-w/2+.001));mt=math.min(mt,math.floor(e.position.y-h/2+.001));mr=math.max(mr,math.ceil(e.position.x+w/2-.001)-1);mb=math.max(mb,math.ceil(e.position.y+h/2-.001)-1) end
   left=math.min(left,math.floor(e.position.x-w/2+.001));top=math.min(top,math.floor(e.position.y-h/2+.001))
   right=math.max(right,math.ceil(e.position.x+w/2-.001)-1);bottom=math.max(bottom,math.ceil(e.position.y+h/2-.001)-1)
  end end
  if ml<math.huge then b.route_machine_bounds={left=ml,top=mt,right=mr,bottom=mb} end
  if left<math.huge then b.route_owner=b.routing_group; b.route_bounds={left=left,top=top,right=right,bottom=bottom} end
 end end
end
work.register('boundary-cells',function(args,state)
 if not state.rects then
  state.rects={};state.index=1;state.maps={cells={},clusters={},machines={}}
  for owner,g in pairs(args.groups) do state.rects[#state.rects+1]={map='cells',owner=owner,left=g.left,top=g.top,right=g.right,bottom=g.bottom} end
  for cluster,g in pairs(args.clusters) do state.rects[#state.rects+1]={map='clusters',owner=cluster,left=g.left,top=g.top,right=g.right,bottom=g.bottom} end
  for _,b in ipairs(args.blocks) do local g=b.route_machine_bounds;if g then state.rects[#state.rects+1]={map='machines',owner=true,left=g.left,top=g.top,right=g.right,bottom=g.bottom} end end
 end
 while state.index<=#state.rects do
  local r=state.rects[state.index];state.x=state.x or r.left;state.y=state.y or r.top
  while state.x<=r.right do
   while state.y<=r.bottom do
    if not work.consume() then return false end
    local k=key(state.x,state.y);local map=state.maps[r.map]
    if r.map=='cells' then map[k]=map[k] and map[k]~=r.owner and 0 or r.owner else map[k]=r.owner end
    state.y=state.y+1
   end
   state.x=state.x+1;state.y=r.top
  end
  state.x=nil;state.y=nil;state.index=state.index+1
 end
 return true,state.maps.cells,state.maps.clusters,state.maps.machines
end)
function M.build(blocks)
 -- Replayed callers receive fresh metadata, but the protected geometry is
 -- unchanged within this routing stage. Restore owners even on a cache hit.
 for i,b in ipairs(blocks) do if b.route_bounds then b.route_owner=b.routing_group or i end end
 return work.cached('routing-boundaries',function()
 local groups,cells,access,machines,owners,cluster_boxes,cluster_cells,owner_clusters={},{},{},{},{},{},{},{}
 for i,b in ipairs(blocks) do local r=b.route_bounds
  if r then local owner=b.route_owner;local g=groups[owner]
   local cluster=b.routing_cluster and ('c'..b.routing_cluster) or ('b'..owner);owner_clusters[owner]=cluster
   local box=cluster_boxes[cluster]
   if not box then cluster_boxes[cluster]={left=r.left,top=r.top,right=r.right,bottom=r.bottom}
   else box.left=math.min(box.left,r.left);box.top=math.min(box.top,r.top);box.right=math.max(box.right,r.right);box.bottom=math.max(box.bottom,r.bottom) end
   if not g then g={left=r.left,top=r.top,right=r.right,bottom=r.bottom};groups[owner]=g
   else g.left=math.min(g.left,r.left);g.top=math.min(g.top,r.top);g.right=math.max(g.right,r.right);g.bottom=math.max(g.bottom,r.bottom) end
  end
 end
 cells,cluster_cells,machines=work.operation('boundary-cells',nil,{groups=groups,clusters=cluster_boxes,blocks=blocks},true)
 local aprons={}
 local function port(p,owner,sign)
  if not p then return end;owners[key(p.x,p.y)]=owner;local g=groups[owner];if not g then return end
  local v=vectors[p.direction or 8];local allowed=access[key(p.x,p.y)] or {};access[key(p.x,p.y)]=allowed
  local x,y=p.x,p.y
  for step=0,math.max(g.right-g.left,g.bottom-g.top)+2 do
   if cells[key(x,y)]==owner then allowed[key(x,y)]=true
   else
    -- Leave a surface landing outside the production footprint. A crossing
    -- may end there without tunnelling through the production header itself.
    if cells[key(x,y)]==nil then
      allowed[key(x,y)]=true;aprons[#aprons+1]={owner=key(p.x,p.y),x=x,y=y,dx=v[2]*sign,dy=-v[1]*sign}
    end
    break
   end
   x,y=x+v[1]*sign,y+v[2]*sign
  end
 end
 for i,b in ipairs(blocks) do local owner=b.routing_group or i
  port(b.product_out,owner,1)
  for _,p in ipairs(b.output_ports or {}) do port(p,owner,1) end
  for _,p in pairs(b.product_outs or {}) do port(p,owner,1) end
  for _,p in ipairs(b.inputs or {}) do if not p.array_local then port(p,owner,-1) end end
 end
 -- One lateral surface landing lets a necessary crossing end OUTSIDE the
 -- block and turn into the inlet. Never overlap another declared approach.
 local claimed={}
 for owner,points in pairs(access) do for k in pairs(points) do claimed[k]=claimed[k] or {};claimed[k][owner]=true end end
 for _,p in ipairs(aprons) do for _,sign in ipairs({1,-1}) do
  local k=key(p.x+p.dx*sign,p.y+p.dy*sign);local free=cells[k]==nil
  for owner in pairs(claimed[k] or {}) do if owner~=p.owner then free=false end end
  if free then access[p.owner][k]=true;claimed[k]=claimed[k] or {};claimed[k][p.owner]=true;break end
 end end
 return cells,access,machines,owners,cluster_cells,owner_clusters,cluster_boxes
 end,true)
end
-- Shift large distribution hubs toward the median of their assigned ports.
-- Only move complete, independent hubs before pipes or belt routes exist.
function M.center_pools(entities,blocks,clearance)
 local right,bottom=-math.huge,-math.huge
 for _,b in ipairs(blocks) do
  if not b.route_bounds then return end
  right=math.max(right,b.route_bounds.right);bottom=math.max(bottom,b.route_bounds.bottom)
 end
 local sources,links={},{}
 for i,b in ipairs(blocks) do
  links[i]={}
  for _,p in ipairs(b.output_ports or {}) do if p.flow_edge then sources[p.flow_edge]={i,p} end end
 end
 for i,b in ipairs(blocks) do for _,p in ipairs(b.inputs or {}) do
  local src=sources[p.flow_edge]
  if src and src[1]~=i then
   table.insert(links[i],{p,src[2]})
   table.insert(links[src[1]],{src[2],p})
  end
 end end
 for i,b in ipairs(blocks) do if b.pool_container and not b.routing_group and not b.route_machine_bounds and #links[i]>=2 then
  local r=b.route_bounds
  local function loss(x,y)
   local sum=0
   for _,v in ipairs(links[i])do sum=sum+math.abs(v[1].x+x-v[2].x)+math.abs(v[1].y+y-v[2].y) end
   return sum
  end
  local function clear(x,y)
   for j,other in ipairs(blocks) do if j~=i then local v=other.route_bounds
    if r.left+x<=v.right+clearance and r.right+x>=v.left-clearance and r.top+y<=v.bottom+clearance and r.bottom+y>=v.top-clearance then return false end
   end end
   return true
  end
  local xs,ys={},{}
  for _,v in ipairs(links[i]) do xs[#xs+1]=v[2].x-v[1].x;ys[#ys+1]=v[2].y-v[1].y end
  table.sort(xs);table.sort(ys)
  local mx,my=xs[math.ceil(#xs/2)],ys[math.ceil(#ys/2)]
  local original=loss(0,0)
  local best,bx,by=original,0,0
  for x=mx-52,mx+52,4 do for y=my-52,my+52,4 do
   local cost=loss(x,y)
   if cost<best and r.left+x>=0 and r.top+y>=0 and r.right+x<=right and r.bottom+y<=bottom and clear(x,y) then best,bx,by=cost,x,y end
  end end
  if best<original*.8 then
   M.translate(b,bx,by)
   r.left=r.left+bx;r.right=r.right+bx;r.top=r.top+by;r.bottom=r.bottom+by
   for j=b.entity_first,b.entity_last do local p=entities[j].position;p.x=p.x+bx;p.y=p.y+by end
  end
 end end
end
return M
