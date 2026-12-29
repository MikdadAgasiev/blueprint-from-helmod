-- Place independent production stages side by side and order related blocks nearby.
-- Returns integer translations; entity and port transforms are applied by control.lua.
local M={}
local work=require("generation_work")
local capacity=require("capacity")
local shape=require("layout_shape")
local flow_layout=require("flow_layout")
local function wire_ports(wire,source,target)
 if wire.source_fluid then return source.fluids[wire.source_fluid],target.fluids[wire.target_fluid] end
 return wire.output and source.outputs[wire.output]or source.output,target.inputs[wire.input]
end
-- A belt must leave the producer and enter the consumer in the indicated
-- travel directions. Opposing the displacement requires a detour.
local function forward(d,x,y)
 if d==4 then return x elseif d==12 then return -x elseif d==0 then return -y end
 return y
end
local function link_cost(wire,a,b,sp,tp,paired)
 local dx,dy=b.x+tp.x-a.x-sp.x,b.y+tp.y-a.y-sp.y
 local length=math.abs(dx)+math.abs(dy)
 if paired and not wire.source_fluid then
  local exits,enters=forward(sp.d,dx,dy),forward(tp.d,dx,dy)
  local straight=sp.d==tp.d and exits==length
  local bends=straight and 0 or (sp.d==tp.d and 2 or 1)
  if exits<0 then bends=bends+2 end
  if enters<0 then bends=bends+2 end
  length=2*length+4*bends
 end
 return (wire.weight or 1)*length
end
function M.plan(blocks,gap,downstream)
  local producers,edges,parents,degree,level={},{},{},{},{}
  for i,b in ipairs(blocks) do
    edges[i]={};parents[i]={};degree[i]=0;level[i]=1
    for _,p in pairs((b.recipe_node or {}).products or {}) do
      producers[p.name]=producers[p.name] or {};producers[p.name][#producers[p.name]+1]=i
    end
  end
  if downstream then
    -- Reverse real allocation edges. Anchor each shared supplier at its first demand.
    for _,w in ipairs(downstream) do edges[w.target][w.source]=true end
  else
  for i,b in ipairs(blocks) do
    for _,p in pairs((b.recipe_node or {}).ingredients or {}) do
      for _,j in ipairs(producers[p.name] or {}) do
        if i~=j and not edges[j][i] then
          edges[j][i]=true;parents[i][j]=true;degree[i]=degree[i]+1
        end
      end
    end
  end
  end
  -- Collapse cyclic recipe groups, rather than abandoning every other block.
  local serial,indices,low,on_stack,stack,component,components=0,{},{},{},{},{},{}
  local function visit(v)
    serial=serial+1;indices[v]=serial;low[v]=serial
    stack[#stack+1]=v;on_stack[v]=true
    for w=1,#blocks do if edges[v][w] then
      if not indices[w] then visit(w);low[v]=math.min(low[v],low[w])
      elseif on_stack[w] then low[v]=math.min(low[v],indices[w]) end
    end end
    if low[v]==indices[v] then
      local group={};components[#components+1]=group
      repeat
        local w=table.remove(stack);on_stack[w]=nil;component[w]=#components;group[#group+1]=w
      until component[v]~=nil
    end
  end
  for i=1,#blocks do if not indices[i] then visit(i) end end
  local group_edges,group_degree,group_level={},{},{}
  for i=1,#components do group_edges[i]={};group_degree[i]=0;group_level[i]=1 end
  for i=1,#blocks do for j in pairs(edges[i]) do
    local a,b=component[i],component[j]
    if a~=b and not group_edges[a][b] then group_edges[a][b]=true;group_degree[b]=group_degree[b]+1 end
  end end
  local queue={}
  for i=1,#components do if group_degree[i]==0 then queue[#queue+1]=i end end
  local head=1
  while queue[head] do
    local i=queue[head];head=head+1
    for j=1,#components do if group_edges[i][j] then
      if downstream then
        group_level[j]=math.min(group_level[j]==1 and math.huge or group_level[j],group_level[i]+1)
      else group_level[j]=math.max(group_level[j],group_level[i]+1) end
      group_degree[j]=group_degree[j]-1
      if group_degree[j]==0 then queue[#queue+1]=j end
    end end
  end
  for i=1,#blocks do level[i]=group_level[component[i]] end
  if downstream then return level end
  local layers={}
  for i=1,#blocks do
    layers[level[i]]=layers[level[i]] or {};table.insert(layers[level[i]],i)
  end
  local rank={};for i=1,#blocks do rank[i]=i end
  -- Barycentric sweeps reduce separation between suppliers and their consumers.
  for sweep=1,4 do
    local backward=sweep%2==0
    for k=1,#layers do
      local layer=layers[backward and (#layers-k+1) or k]
      local score={}
      for _,i in ipairs(layer) do
        local total,n=0,0
        for j in pairs(backward and edges[i] or parents[i]) do total=total+rank[j];n=n+1 end
        score[i]=n>0 and total/n or rank[i]
      end
      table.sort(layer,function(a,b) if score[a]==score[b] then return a<b end;return score[a]<score[b] end)
      for r,i in ipairs(layer) do rank[i]=r end
    end
  end
  local widths,heights,max_width={},{},0
  for k,layer in ipairs(layers) do
    local w,h=0,0
    for _,i in ipairs(layer) do local b=blocks[i];w=w+b.layout_width+math.max(2,math.min(gap or 8,6));h=math.max(h,b.layout_height) end
    widths[k]=math.max(0,w-math.max(2,math.min(gap or 8,6)));heights[k]=h;max_width=math.max(max_width,widths[k])
  end
  local shifts,y={},0
  for k,layer in ipairs(layers) do
    local x=math.floor((max_width-widths[k])/2)
    for _,i in ipairs(layer) do
      local b=blocks[i]
      shifts[i]={x=x-b.layout_left,y=y-b.layout_top}
      x=x+b.layout_width+math.max(2,math.min(gap or 8,6))
    end
    y=y+heights[k]+(gap or 8)
  end
  return shifts
end
-- A liquid chain can share side corridors while consecutive stages touch.
-- Use dependency order, then let dense refinement improve this compact seed.
function M.fluid_strip(blocks)
 local staged=M.plan(blocks,0);local order={};local width=0
 for i,b in ipairs(blocks)do order[#order+1]=i;width=math.max(width,b.layout_width)end
 table.sort(order,function(a,b)
  local ay,by=blocks[a].layout_top+staged[a].y,blocks[b].layout_top+staged[b].y
  if ay~=by then return ay<by end
  local ax,bx=blocks[a].layout_left+staged[a].x,blocks[b].layout_left+staged[b].x
  if ax~=bx then return ax<bx end;return a<b
 end)
 local shifts,y={},0
 for _,i in ipairs(order)do local b=blocks[i]
  shifts[i]={x=width-b.layout_width-b.layout_left,y=y-b.layout_top,turn=0};y=y+b.layout_height
 end
 return shifts
end
-- Pack individual blocks instead of reserving a full-height production row.
-- Multiple bounded widths provide alternatives when compact geometry blocks routes.
function M.compact(blocks,gap,factor,balanced,ratio)
  gap=gap or 2
  local staged=M.plan(blocks,gap);local order={};local area,maxw=0,0
  for i,b in ipairs(blocks) do order[#order+1]=i;area=area+(b.layout_width+gap)*(b.layout_height+gap);maxw=math.max(maxw,b.layout_width) end
  table.sort(order,function(a,b)
    local ay=blocks[a].layout_top+staged[a].y;local by=blocks[b].layout_top+staged[b].y
    if ay~=by then return ay<by end
    return blocks[a].layout_left+staged[a].x<blocks[b].layout_left+staged[b].x
  end)
  local limit=math.max(maxw,math.ceil(math.sqrt(area*(ratio or 1))*(ratio and 1 or (factor or 1))))
  local placed,shifts={},{};local right,bottom=0,0
  local producers={}
  for _,i in ipairs(order) do
    local b=blocks[i];local w,h=b.layout_width,b.layout_height
    local xs,ys={[0]=true},{[0]=true}
    for _,r in pairs(placed) do xs[r.x+r.w+gap]=true;xs[math.max(0,r.x-w-gap)]=true;ys[r.y+r.h+gap]=true end
    local parents={}
    for _,v in pairs((b.recipe_node or {}).ingredients or {}) do
      for _,j in ipairs(producers[v.name] or {}) do parents[j]=true end
    end
    local best
    for x in pairs(xs) do if x+w<=limit then for y in pairs(ys) do
      local free=true
      for _,r in pairs(placed) do
        if x<r.x+r.w+gap and x+w+gap>r.x and y<r.y+r.h+gap and y+h+gap>r.y then free=false;break end
      end
      if free then
        local rr,bb=math.max(right,x+w),math.max(bottom,y+h);local distance=0
        for j in pairs(parents) do local r=placed[j];distance=distance+math.abs(x+w/2-r.x-r.w/2)+math.abs(y-r.y-r.h) end
        local score=ratio and (rr*bb+shape.penalty(rr,bb,ratio)*4+distance*2) or balanced and (bb*limit+rr*0.1+distance*0.2) or (rr*bb+distance*3+math.abs(rr-bb)*2)
        if not best or score<best.score or (score==best.score and (y<best.y or (y==best.y and x<best.x))) then best={x=x,y=y,score=score,right=rr,bottom=bb} end
      end
    end end end
    assert(best,'compact packing must permit a new bottom row')
    placed[i]={x=best.x,y=best.y,w=w,h=h};right,bottom=best.right,best.bottom
    shifts[i]={x=best.x-b.layout_left,y=best.y-b.layout_top}
    for _,v in pairs((b.recipe_node or {}).products or {}) do producers[v.name]=producers[v.name] or {};table.insert(producers[v.name],i) end
  end
  return shifts
end
-- Refine the whole two-dimensional placement, including previously placed suppliers.
-- Moving a block must not reserve the empty remainder of a production stage.
-- Only one rectangle changes during a refinement step. Keep contributions
-- between all other rectangles outside the inner search loop.
local function corridor_overlap(p,a)
 return math.max(0,math.min(p.r,a.x+a.w)-math.max(p.l,a.x))*math.max(0,math.min(p.b,a.y+a.h)-math.max(p.t,a.y))
end
-- Index fixed geometry once per placement search. FMF blocks can expose
-- thousands of approach points; candidate scoring must not scan them all.
local function bucket(index,x,y)
 local row=index[x];if not row then row={};index[x]=row end
 local cell=row[y];if not cell then cell={};row[y]=cell end;return cell
end
local function point_count(index,a)
 local total=0
 for x=math.floor(a.x/8),math.floor((a.x+a.w-.001)/8)do local row=index[x]
  if row then for y=math.floor(a.y/8),math.floor((a.y+a.h-.001)/8)do local cell=row[y]
   if cell then
    if a.x<=x*8 and a.y<=y*8 and a.x+a.w>=(x+1)*8 and a.y+a.h>=(y+1)*8 then total=total+#cell
    else for _,p in ipairs(cell)do if p.x>=a.x and p.x<a.x+a.w and p.y>=a.y and p.y<a.y+a.h then total=total+1 end end end
   end
  end end
 end
 return total
end
-- Build the complete rectangle index before testing any approach points.
-- Keep its cursors in the dense-block state rather than doing it in one tick.
local function fixed_score(rects,geometry,wires,moving,s)
  if not s.score then
    s.score={l=math.huge,t=math.huge,r=-math.huge,b=-math.huge,distance=0,blocked=0,stubs={},corridors={},points={},rectangles={}}
    s.i=1;s.wire=1
  end
  local c=s.score
  s.index=s.index or 1
  while s.index<=#rects do
    if not work.consume() then return false end
    local a=rects[s.index]
    if s.index~=moving then
        for x=math.floor(a.x/8),math.floor((a.x+a.w-.001)/8)do
         for y=math.floor(a.y/8),math.floor((a.y+a.h-.001)/8)do
          local cell=bucket(c.rectangles,x,y);cell[#cell+1]=a
         end
        end
    end
    s.index=s.index+1
  end
  while s.i<=#rects do
    local i=s.i;local a=rects[i]
    if i==moving then s.i=s.i+1 else
      if not s.phase then
        if not work.consume() then return false end
        c.l=math.min(c.l,a.x);c.t=math.min(c.t,a.y);c.r=math.max(c.r,a.x+a.w);c.b=math.max(c.b,a.y+a.h)
        s.phase='corridors';s.port=1
      end
      local ports=geometry[i][a.turn]
      while s.phase=='corridors' and s.port<=#(ports.corridors or {}) do
        if not s.point then
          local p=ports.corridors[s.port]
          s.point={l=a.x+p.l,t=a.y+p.t,r=a.x+p.r,b=a.y+p.b};s.j=1
          c.corridors[#c.corridors+1]=s.point
        end
        while s.j<=#rects do
          if not work.consume() then return false end
          local last=math.min(#rects,s.j+31)
          for j=s.j,last do local v=rects[j]
            if j~=i and j~=moving then c.blocked=c.blocked+corridor_overlap(s.point,v) end
          end
          s.j=last+1
        end
        s.point=nil;s.port=s.port+1
      end
      if s.phase=='corridors' then s.phase='stubs';s.port=1 end
      while s.port<=#ports.stubs do
        if not work.consume() then return false end
        local p=ports.stubs[s.port]
        local x,y=a.x+p.x,a.y+p.y
        local bx,by=math.floor(x/8),math.floor(y/8)
        local cell=bucket(c.points,bx,by)
        local point={x=x,y=y}
        cell[#cell+1]=point;c.stubs[#c.stubs+1]=point
        local row=c.rectangles[bx]
        local nearby=row and row[by]
        if nearby then
          for _,v in ipairs(nearby) do
            if v~=a and x>=v.x and x<v.x+v.w and y>=v.y and y<v.y+v.h then c.blocked=c.blocked+1 end
          end
        end
        s.port=s.port+1
      end
      s.phase=nil;s.i=s.i+1
    end
  end
  while s.wire<=#wires do
    if not work.consume() then return false end
    local wire=wires[s.wire];s.wire=s.wire+1
    if wire.source~=moving and wire.target~=moving then
      local a,v=rects[wire.source],rects[wire.target]
      local sp,tp=wire_ports(wire,geometry[wire.source][a.turn],geometry[wire.target][v.turn])
      c.distance=c.distance+link_cost(wire,a,v,sp,tp,#rects==2)
    end
  end
  return true,c
end
-- The distance to the external edge is affine in the layout bounds.
-- Accumulate fixed ports once per block, leaving only moving ports to score.
local function edge_cost(boundary,j,v,g,counts)
  local cost=0
  for _,index in ipairs(boundary.raw[j] or {}) do
    local p=g.inputs[index]
    cost=cost+v.x+p.x+math.min((p.d-4)%16,(4-p.d)%16)*3
    counts.raw=counts.raw+1
  end
  local function terminal(p)
    local x,y=v.x+p.x,v.y+p.y;local side=boundary.side
    cost=cost+(side==0 and y or side==4 and -x or side==8 and -y or x)
      +math.min((p.d-side)%16,(side-p.d)%16)*3
    counts.outputs=counts.outputs+1
  end
  local ports=boundary.terminal_ports[j]
  if ports and #ports>0 then for _,index in ipairs(ports) do terminal(g.outputs[index]) end
  elseif boundary.terminal[j] and g.output then terminal(g.output) end
  return cost
end
local function moving_score(rects,geometry,wires,i,c,ratio,boundary)
  local a=rects[i];local l,t,r,b=math.min(c.l,a.x),math.min(c.t,a.y),math.max(c.r,a.x+a.w),math.max(c.b,a.y+a.h)
  local distance,blocked=c.distance,c.blocked
  for _,p in ipairs(c.corridors) do blocked=blocked+corridor_overlap(p,a) end
  for _,p in ipairs(geometry[i][a.turn].corridors or {}) do
    local q={l=a.x+p.l,t=a.y+p.t,r=a.x+p.r,b=a.y+p.b}
    for j,v in ipairs(rects) do if j~=i then blocked=blocked+corridor_overlap(q,v) end end
  end
  blocked=blocked+point_count(c.points,a)
  for _,p in ipairs(geometry[i][a.turn].stubs) do
    local x,y=a.x+p.x,a.y+p.y
    local row=c.rectangles[math.floor(x/8)];local cell=row and row[math.floor(y/8)]
    for _,v in ipairs(cell or {})do if x>=v.x and x<v.x+v.w and y>=v.y and y<v.y+v.h then blocked=blocked+1 end end
  end
  for _,wire in ipairs(wires) do if wire.source==i or wire.target==i then
    local source,target=rects[wire.source],rects[wire.target]
    local sp,tp=wire_ports(wire,geometry[wire.source][source.turn],geometry[wire.target][target.turn])
    distance=distance+link_cost(wire,source,target,sp,tp,#rects==2)
  end end
  local external=0
  if boundary then
    local counts={raw=c.raw,outputs=c.outputs}
    local variable=edge_cost(boundary,i,a,geometry[i][a.turn],counts)
    local side=boundary.side
    local edge=side==0 and -t or side==4 and r or side==8 and b or -l
    external=c.external+variable-counts.raw*l+counts.outputs*edge
  end
  return (r-l)*(b-t)*4+shape.penalty(r-l,b-t,ratio)*16+external*8+distance*6+(r-l+b-t)+blocked*1000000000000
end
local function dense_block_step(args,saved)
 local rects,blocks,geometry,wires,i,gap=args.rects,args.blocks,args.geometry,args.wires,args.i,args.gap
 if not saved.fixed then
  saved.fixed_work=saved.fixed_work or {}
  local done,value=fixed_score(rects,geometry,wires,i,saved.fixed_work)
  if not done then return false end
  value.links={}
  for _,wire in ipairs(wires) do
    if wire.source==i or wire.target==i then value.links[#value.links+1]=wire end
  end
  if args.boundary then
    value.raw,value.outputs,value.external=0,0,0
    for j,v in ipairs(rects) do if j~=i then
      value.external=value.external+edge_cost(args.boundary,j,v,geometry[j][v.turn],value)
    end end
  end
  saved.fixed=value;saved.fixed_work=nil
 end
 local function score()return moving_score(rects,geometry,saved.fixed.links,i,saved.fixed,args.ratio,args.boundary)end
        local a=rects[i]
        if saved.ox==nil then saved.ox=a.x;saved.oy=a.y;saved.ot=a.turn end
        local ox,oy,ot=saved.ox,saved.oy,saved.ot
        if not saved.turn then saved.turn=0;saved.bx=ox;saved.by=oy;saved.bt=ot;saved.best=score() end
        while saved.turn<=3 do
          local turn=saved.turn
          a.turn=turn;a.w=turn%2==0 and blocks[i].layout_width or blocks[i].layout_height;a.h=turn%2==0 and blocks[i].layout_height or blocks[i].layout_width
          if not saved.xx then
            local xs,ys={[ox]=true,[0]=true},{[oy]=true,[0]=true}
            for j,v in ipairs(rects) do if i~=j then
              xs[v.x]=true;xs[v.x+v.w-a.w]=true;xs[v.x+v.w+gap]=true;xs[v.x-a.w-gap]=true
              ys[v.y]=true;ys[v.y+v.h-a.h]=true;ys[v.y+v.h+gap]=true;ys[v.y-a.h-gap]=true
              if args.approach then
                xs[v.x+v.w+args.approach]=true;xs[v.x-a.w-args.approach]=true
                ys[v.y+v.h+args.approach]=true;ys[v.y-a.h-args.approach]=true
                local ac=geometry[i][turn].clearance or {};local vc=geometry[j][v.turn].clearance or {}
                xs[v.x+v.w+math.max(ac[12] or 0,vc[4] or 0)]=true;xs[v.x-a.w-math.max(ac[4] or 0,vc[12] or 0)]=true
                ys[v.y+v.h+math.max(ac[0] or 0,vc[8] or 0)]=true;ys[v.y-a.h-math.max(ac[8] or 0,vc[0] or 0)]=true
              end
            end end
            -- Align actual resource ports as well as rectangle edges. Ports use
            -- cell centres, so the difference is an integer translation.
            for _,wire in ipairs((args.align_ports or #rects==2) and wires or {}) do
              if wire.source==i or wire.target==i then
                local source,target=rects[wire.source],rects[wire.target]
                local sp,tp=wire_ports(wire,geometry[wire.source][source.turn],geometry[wire.target][target.turn])
                if wire.source==i then
                  xs[target.x+tp.x-sp.x]=true;ys[target.y+tp.y-sp.y]=true
                else
                  xs[source.x+sp.x-tp.x]=true;ys[source.y+sp.y-tp.y]=true
                end
              end
            end
            local xx,yy={},{};for x in pairs(xs) do xx[#xx+1]=x end;for y in pairs(ys) do yy[#yy+1]=y end
            table.sort(xx);table.sort(yy)
            -- Uniform boundary samples retain the full extent, with the old
            -- position always present. Bound the Cartesian product in normal mode.
            local function sample(values,origin)
              if not args.axis_limit or #values<=args.axis_limit then return values end
              local picked={[origin]=true};local result={}
              for n=0,args.axis_limit-2 do picked[values[1+math.floor(n*(#values-1)/(args.axis_limit-2))]]=true end
              for v in pairs(picked) do result[#result+1]=v end;table.sort(result);return result
            end
            saved.xx=sample(xx,ox);saved.yy=sample(yy,oy);saved.xi=1;saved.yi=1
          end
          while saved.xi<=#saved.xx do
            local x,y=saved.xx[saved.xi],saved.yy[saved.yi]
            -- Reuse the horizontal overlap test for the full column.
            if not saved.column then
              if not work.consume(8) then return false end
              saved.column={}
              for j,v in ipairs(rects) do
                if i~=j and x<v.x+v.w+gap and x+a.w+gap>v.x then
                  saved.column[#saved.column+1]=v
                end
              end
            end
            local free=true
            for _,v in ipairs(saved.column) do
              if y<v.y+v.h+gap and y+a.h+gap>v.y then free=false;break end
            end
            if not work.consume(free and 12 or 1) then return false end
            if free then
              a.x=x;a.y=y;local value=score()
              if value<saved.best then saved.bx=x;saved.by=y;saved.bt=turn;saved.best=value end
            end
            saved.yi=saved.yi+1
            if saved.yi>#saved.yy then saved.yi=1;saved.xi=saved.xi+1;saved.column=nil end
          end
          saved.turn=turn+1;saved.xx=nil;saved.yy=nil
        end
        return true,{x=saved.bx,y=saved.by,turn=saved.bt}
end
work.register('dense-block',dense_block_step)
-- A single move cannot occupy a better slot while its current tenant is
-- still there. Exchange equal footprints without consuming any new corridor.
local function exchange(rects,blocks,geometry,wires,boundary)
 local links={}
 for i in ipairs(rects) do links[i]={} end
 for _,w in ipairs(wires) do
  for _,i in ipairs({w.source,w.target}) do links[i][#links[i]+1]=w end
 end
 local function cost(i,j)
  local total=0
  for _,w in ipairs(links[i]) do
   if w.source~=j and w.target~=j then
    local a,b=rects[w.source],rects[w.target]
    local sp,tp=wire_ports(w,geometry[w.source][a.turn],geometry[w.target][b.turn])
    total=total+link_cost(w,a,b,sp,tp,false)
   end
  end
  return total
 end
 local function clear(i)
  local a=rects[i]
  for _,p in ipairs(geometry[i][a.turn].stubs) do
   local x,y=a.x+p.x,a.y+p.y
   for k,r in ipairs(rects) do
    if k~=i and x>=r.x and x<r.x+r.w and y>=r.y and y<r.y+r.h then return false end
   end
  end
  return true
 end
 local function internal(i)
  return blocks[i].pool_container and (not boundary or (#boundary.raw[i]==0 and not boundary.terminal[i] and #boundary.terminal_ports[i]==0))
 end
 local best=0
 local left,right,lt,rt
 local function swap(a,b)
  a.x,b.x=b.x,a.x;a.y,b.y=b.y,a.y
  a.w,b.w=b.w,a.w;a.h,b.h=b.h,a.h
 end
 for i,a in ipairs(rects) do if internal(i) then
  for j=i+1,#rects do local b=rects[j]
   local straight=a.w==b.w and a.h==b.h
   if (straight or (a.w==b.h and a.h==b.w)) and internal(j) then
    local before=cost(i)+cost(j,i)
    local at,bt=a.turn,b.turn
    swap(a,b)
    for n=straight and 0 or 1,3,2 do for m=straight and 0 or 1,3,2 do
     a.turn=(at+n)%4;b.turn=(bt+m)%4
     local gain=before-cost(i)-cost(j,i)
     if gain>best and clear(i) and clear(j) then best,left,right,lt,rt=gain,i,j,a.turn,b.turn end
    end end
    swap(a,b);a.turn,b.turn=at,bt
   end
  end
 end end
 if left then
  swap(rects[left],rects[right])
  rects[left].turn,rects[right].turn=lt,rt
 end
 return left,right,best
end
-- Compact across the production flow. Move the outer row and carry any
-- neighbours needed to keep both machine footprints and port approaches free.
local function compact_rows(rects,geometry,wires,gap)
 local order,bottom={},-math.huge
 for i,r in ipairs(rects) do order[i]=i;bottom=math.max(bottom,r.y+r.h) end
 table.sort(order,function(i,j)
  return rects[i].y<rects[j].y or (rects[i].y==rects[j].y and i<j)
 end)
 local function clearance(i,j,above,space)
  local r,v=rects[i],rects[j]
  for _,p in ipairs(geometry[i][r.turn].stubs) do
   local x=r.x+p.x
   if x>=v.x and x<v.x+v.w then
    local y=r.y+p.y-v.y
    local free=above and -y or y-v.h
    if free>=0 then space=math.min(space,math.floor(free)) end
   end
  end
  return space
 end
 local move,extra={},true
 for k=#order,1,-1 do
  local i=order[k];local r=rects[i]
  local d=math.max(0,r.y+r.h-bottom+gap+1)
  for n=k+1,#order do
   local j=order[n];local v=rects[j]
   if move[j]>d then
    local space=math.huge
    if r.x<v.x+v.w+gap and v.x<r.x+r.w+gap then space=v.y-r.y-r.h-gap end
    space=clearance(i,j,true,space)
    space=clearance(j,i,false,space)
    d=math.max(d,move[j]-space)
   end
  end
  -- Take the extra tile only if it does not pull another block into the group.
  if d==1 then extra=false end
  move[i]=d
 end
 local gain=0
 for i,r in ipairs(rects) do
  if not extra then move[i]=math.max(0,move[i]-1) end
 end
 for _,w in ipairs(wires) do
  local i,j=w.source,w.target
  if move[i]~=move[j] then
   local a,b=rects[i],rects[j]
   local sp,tp=wire_ports(w,geometry[i][a.turn],geometry[j][b.turn])
   local dy=a.y+sp.y-b.y-tp.y
   gain=gain+(w.weight or 1)*(math.abs(dy)-math.abs(dy-move[i]+move[j]))
  end
 end
 if gain>0 then for i,r in ipairs(rects) do r.y=r.y-move[i] end end
end
-- Slide blocks toward their connected ports within the current envelope.
-- Never cross another footprint or take the turning space of a belt stub.
local function shorten_links(rects,geometry,wires,gap,groups,depots,boundary)
 local links={}
 for i in ipairs(rects)do links[i]={} end
 for _,w in ipairs(wires)do
  local i,j=w.source,w.target
  local a,b=rects[i],rects[j]
  local u,v=wire_ports(w,geometry[i][a.turn],geometry[j][b.turn])
  local function add(i,j,u,v)
   local t=links[i];t[#t+1]={other=j,x=v.x-u.x,y=v.y-u.y,weight=w.weight or 1}
  end
  add(i,j,u,v);add(j,i,v,u)
 end
 -- Apply just one depot move, keeping the other routing aisles stable.
 local best
 local function slide(axis,cross,size,width)
  local left,right=math.huge,-math.huge
  for _,r in ipairs(rects)do left=math.min(left,r[axis]);right=math.max(right,r[axis]+r[size]) end
  for i,r in ipairs(rects)do if #links[i]>0 and
    (not depots or (depots[i].pool_container and (not boundary or (#boundary.raw[i]==0 and not boundary.terminal[i] and #boundary.terminal_ports[i]==0)))) and
    (groups or r[axis]<=left+2*gap or r[axis]+r[size]>=right-2*gap) then
   local low,high=left-r[axis],right-r[axis]-r[size]
   local function avoid(x,w,y,h)
    if x+w<=y then high=math.min(high,y-x-w)
    elseif y+h<=x then low=math.max(low,y+h-x)
    else low,high=0,0 end
   end
   local function stubs(a,b,k,sign)
    for _,p in ipairs(geometry[k][a.turn].stubs)do
     local c=a[cross]+p[cross]
     if c>=b[cross] and c<b[cross]+b[width] then
      local x=a[axis]+math.floor(p[axis])
      if sign==1 then avoid(x,1,b[axis],b[size]) else avoid(b[axis],b[size],x,1) end
     end
    end
   end
   for j,v in ipairs(rects)do if i~=j then
    if r[cross]<v[cross]+v[width]+gap and v[cross]<r[cross]+r[width]+gap then
     avoid(r[axis],r[size]+gap,v[axis],v[size]+gap)
    end
    stubs(r,v,i,1);stubs(v,r,j,-1)
    if low==0 and high==0 then break end
   end end
   -- Preserve turning corridors on both sides of each group.
   local function clear(step)
    local function blocked(a,k,b,delta)
     for _,p in ipairs(geometry[k][a.turn].corridors or {}) do
      local x=a.x+(axis=='x' and delta or 0)
      local y=a.y+(axis=='y' and delta or 0)
      if x+p.l<b.x+b.w and x+p.r>b.x and y+p.t<b.y+b.h and y+p.b>b.y then return true end
     end
    end
    for j,v in ipairs(rects) do if i~=j and (blocked(r,i,v,step) or blocked(v,j,r,-step)) then return false end end
    return true
   end
   if depots then
    -- The median of port offsets minimizes total distance on this axis.
    local offsets={}
    for k,w in ipairs(links[i]) do offsets[k]=rects[w.other][axis]+w[axis]-r[axis] end
    table.sort(offsets)
    local lower=offsets[math.ceil(#offsets/2)]
    local upper=offsets[math.floor(#offsets/2)+1]
    local step=math.max(low,math.min(high,math.max(lower,math.min(0,upper))))
    if step~=0 and low<=0 and high>=0 and clear(step) then
     local gain=0
     for _,d in ipairs(offsets) do gain=gain+math.abs(d)-math.abs(d-step) end
     if gain>0 and (not best or gain>best.gain) then best={gain=gain,r=r,axis=axis,step=step} end
    end
   elseif groups or low==0 or high==0 then
    for step=-1,1,2 do if step>=low and step<=high then
     local gain=0
     for _,w in ipairs(links[i])do
      local d=rects[w.other][axis]+w[axis]-r[axis]
      local delta=math.abs(d)-math.abs(d-step)
      if groups and delta<0 then gain=0;break end
      gain=gain+w.weight*delta
     end
     -- A wide aisle is shared. Only move for more than one full link there.
     if gain>0 and (not groups or ((gap==0 or gain>1) and clear(step))) then r[axis]=r[axis]+step;break end
    end end
   end
  end end
 end
 slide('x','y','w','h');slide('y','x','h','w')
 if best then best.r[best.axis]=best.r[best.axis]+best.step end
end
function M.assign_stages(blocks)
 local wires=flow_layout.wires(blocks)
 for _,link in ipairs(flow_layout.fluid_wires(blocks)) do wires[#wires+1]=link end
 local levels=M.plan(blocks,0,wires)
 for i,b in ipairs(blocks) do b.delivery_stage=levels[i] end
end

-- Place one supplier at a time. Every committed link reserves a pair of
-- orthogonal segments. Subsequent stages may not build over these channels.
local function stage_step(args,s)
 local blocks,geo,wires=args.blocks,args.geometry,args.wires
 if not s.order then
  s.level=M.plan(blocks,0,wires)
  s.order={};s.links={};s.placed={};s.channels={};s.head=1
  for i in ipairs(blocks) do s.order[i]=i;s.links[i]={} end
  for _,w in ipairs(wires) do
   table.insert(s.links[w.source],w);table.insert(s.links[w.target],w)
  end
  table.sort(s.order,function(i,j)
   if s.level[i]~=s.level[j] then return s.level[i]<s.level[j] end
   if #s.links[i]~=#s.links[j] then return #s.links[i]>#s.links[j] end
   return i<j
  end)
 end
 local gap=args.gap
 local function hits(a,b,g)
  return a.x<b.x+b.w+g and b.x<a.x+a.w+g and a.y<b.y+b.h+g and b.y<a.y+a.h+g
 end
 local function plan(i,r,record)
  local cost=0
  for _,w in ipairs(s.links[i]) do
   local a=w.source==i and r or s.placed[w.source]
   local b=w.target==i and r or s.placed[w.target]
   if a and b then
    local u,v=wire_ports(w,geo[w.source][a.turn],geo[w.target][b.turn])
    local x,y=math.floor(a.x+u.x),math.floor(a.y+u.y)
    local xx,yy=math.floor(b.x+v.x),math.floor(b.y+v.y)
    local function elbow(horizontal)
     local h={x=math.min(x,xx),y=horizontal and y or yy,w=math.abs(xx-x)+1,h=1}
     local t={x=horizontal and xx or x,y=math.min(y,yy),w=1,h=math.abs(yy-y)+1}
     local penalty=0
     for _,p in pairs(s.placed)do
      if p~=a and p~=b and (hits(h,p,0) or hits(t,p,0)) then penalty=penalty+80 end
     end
     return penalty,h,t
    end
    local d,h,t=elbow(u.d%8==4)
    if d>0 then local e,j,k=elbow(u.d%8~=4);if e<d then d,h,t=e,j,k end end
    cost=cost+d+link_cost(w,a,b,u,v,true)
    if record then table.insert(s.channels,h);table.insert(s.channels,t) end
   end
  end
  return cost
 end
 while s.head<=#blocks do
  local i=s.order[s.head];local b=blocks[i]
  if not s.candidates then
   local near,seen={},{}
   for _,w in ipairs(s.links[i]) do
    local j=w.source==i and w.target or w.source
    if s.placed[j] and not seen[j] then near[#near+1]=j;seen[j]=true end
   end
   if #near==0 and s.head>1 then near[1]=s.order[1] end
   -- A supplier may not fit immediately beside its consumer. Search the
   -- neighbouring blocks before extending the full factory perimeter.
   local anchors=#near
   if anchors>0 then
    local candidates={}
    for j,p in pairs(s.placed)do if not seen[j] then
     local distance=math.huge
     for _,k in ipairs(near)do
      local a=s.placed[k]
      distance=math.min(distance,math.abs(p.x-a.x)+math.abs(p.y-a.y))
     end
     candidates[#candidates+1]={index=j,distance=distance}
    end end
    table.sort(candidates,function(a,b)
     if a.distance~=b.distance then return a.distance<b.distance end
     return a.index<b.index
    end)
    for k=1,math.min(12,#candidates) do near[#near+1]=candidates[k].index end
   end
   s.candidates={};s.next=1
   for turn=0,3 do
    local w,h=b.layout_width,b.layout_height
    if turn%2==1 then w,h=h,w end
    local function add(x,y)
     table.insert(s.candidates,{x=math.floor(x),y=math.floor(y),w=w,h=h,turn=turn})
    end
    if s.head==1 then add(0,0) else
     for rank,j in ipairs(near)do
      local a=s.placed[j]
      for _,f in ipairs(rank<=anchors and {0,.5,1} or {0,1})do
       local x,y=a.x+(a.w-w)*f,a.y+(a.h-h)*f
       add(x,a.y-h-gap);add(x,a.y+a.h+gap)
       add(a.x-w-gap,y);add(a.x+a.w+gap,y)
      end
     end
     local a=s.placed[near[1]]
     add(a.x,s.top-h-gap);add(a.x,s.bottom+gap)
     add(s.left-w-gap,a.y);add(s.right+gap,a.y)
     if args.boundary and #args.boundary.raw[i]>0 then
      for _,j in ipairs(near) do local p=s.placed[j]
       add(s.left,p.y-h-gap);add(s.left,p.y+p.h+gap)
       add(p.x-w-gap,p.y)
      end
     end
    end
   end
  end
  while s.next<=#s.candidates do
   if not work.consume(100) then return false end
   local r=s.candidates[s.next];s.next=s.next+1
   local free=true
   for _,p in pairs(s.placed)do if hits(r,p,gap)then free=false;break end end
   if free then for _,p in ipairs(s.channels)do if hits(r,p,0)then free=false;break end end end
   if free then
    local l,t=math.min(s.left or r.x,r.x),math.min(s.top or r.y,r.y)
    local right,bottom=math.max(s.right or r.x,r.x+r.w),math.max(s.bottom or r.y,r.y+r.h)
    local width,height=right-l,bottom-t
    local score=plan(i,r,false)*3+width+height+width*height/10+shape.penalty(width,height,args.ratio)
    if args.boundary then
     for _,slot in ipairs(args.boundary.raw[i]) do
      local port=geo[i][r.turn].inputs[slot]
      score=score+10*(r.x+port.x-l)+30*math.min((port.d-4)%16,(4-port.d)%16)
     end
     -- Do not bury the final outlet while placing earlier stages.
     local terminal=s.placed[s.order[1]]
     if terminal then
      local side=args.boundary.side
      score=score+8*(side==0 and terminal.y-t or side==4 and right-terminal.x-terminal.w or side==8 and bottom-terminal.y-terminal.h or terminal.x-l)
     end
    end
    if s.head==1 and r.turn~=args.rects[i].turn then score=score+10000 end
    if not s.best or score<s.best.score then s.best={r=r,l=l,t=t,right=right,bottom=bottom,score=score} end
   end
  end
  local best=s.best
  if not best then return true,nil end
  plan(i,best.r,true)
  -- A branch needed by a later stage keeps its own approach, even if a
  -- different consumer already has a route to this supplier.
  for _,w in ipairs(s.links[i]) do
   local source=w.source==i
   local j=source and w.target or w.source
   if not s.placed[j] then
    local g=geo[i][best.r.turn]
    local p
    if source then p=w.source_fluid and g.fluids[w.source_fluid] or w.output and g.outputs[w.output] or g.output
    else p=w.target_fluid and g.fluids[w.target_fluid] or g.inputs[w.input] end
    local x,y=best.r.x+math.floor(p.x),best.r.y+math.floor(p.y)
    local dx,dy=forward(p.d,1,0),forward(p.d,0,1)
    local step=source and 3 or -3
    s.channels[#s.channels+1]={x=math.min(x,x+step*dx),y=math.min(y,y+step*dy),w=1+3*math.abs(dx),h=1+3*math.abs(dy)}
   end
  end
  s.placed[i]=best.r;s.left=best.l;s.top=best.t;s.right=best.right;s.bottom=best.bottom
  s.candidates=nil;s.best=nil;s.head=s.head+1
 end
 local shifts={}
 for i,b in ipairs(blocks)do local r=s.placed[i]
  shifts[i]={x=r.x-s.left-b.layout_left,y=r.y-s.top-b.layout_top,turn=r.turn,stage=s.level[i]}
 end
 return true,shifts
end
work.register('consumer-stages',stage_step)

function M.dense(blocks,gap,factor,align_ports,ratio,thorough,boundary_side,flow_aware,approach,initial,compact_groups,staged)
 return work.cached("dense-layout",function()
  local prepared=work.cached("dense-preparation",function()
  local boundary
  local seeds={};local seed_blocks={}
  if boundary_side~=nil then
    local terminal_only=type(boundary_side)=='table' and boundary_side.terminal_only
    if type(boundary_side)=='table' then boundary_side=boundary_side.side end
    boundary={raw={},terminal={},terminal_ports={},side=boundary_side};local produced,consumed={},{}
    for _,b in ipairs(blocks) do
      for _,name in ipairs(b.products or {}) do produced[name]=true end
      for _,p in ipairs(b.inputs or {}) do consumed[p.ingredient]=true end
    end
    for i,b in ipairs(blocks) do
      boundary.raw[i]={}
      for index,p in ipairs(b.inputs or {}) do if not terminal_only and not produced[p.ingredient] then boundary.raw[i][#boundary.raw[i]+1]=index end end
      if not terminal_only then for _,name in ipairs(b.products or {}) do if not consumed[name] then boundary.terminal[i]=true end end end
      if b.layout_terminal_only then boundary.terminal[i]=true end
      boundary.terminal_ports[i]={};for index,p in ipairs(b.layout_output_ports or {}) do if p.graph_terminal then boundary.terminal_ports[i][#boundary.terminal_ports[i]+1]=index end end
      local best,turn
      for n=0,3 do local value=0
        for _,index in ipairs(boundary.raw[i]) do local d=((b.layout_input_dirs or {})[index] or 8)+n*4;value=value+math.min((d-4)%16,(4-d)%16) end
        if #boundary.terminal_ports[i]>0 then
         for _,index in ipairs(boundary.terminal_ports[i]) do local d=(b.layout_output_ports[index].direction or b.layout_output_dir or 8)+n*4;value=value+math.min((d-boundary_side)%16,(boundary_side-d)%16) end
        elseif boundary.terminal[i] then local d=(b.layout_output_dir or 8)+n*4;value=value+math.min((d-boundary_side)%16,(boundary_side-d)%16) end
        if not best or value<best then best=value;turn=n end
      end
      seeds[i]=turn
    end
  end
  if initial then for i,d in ipairs(initial) do seeds[i]=d.turn or 0 end end
  for i,b in ipairs(blocks) do local q={};for k,v in pairs(b) do q[k]=v end
    if (seeds[i] or 0)%2==1 then q.layout_width,q.layout_height=q.layout_height,q.layout_width end;seed_blocks[i]=q
  end
  local shifts=work.cached('dense-seed',function()if staged then
    local seed={};for i,b in ipairs(blocks)do seed[i]={x=-b.layout_left,y=-b.layout_top} end
    return seed
  end
  return initial or M.compact(seed_blocks,gap,factor,true,ratio)end,true)
  work.section_boundary()
  local rects={}
  for i,b in ipairs(blocks) do
    rects[i]={x=b.layout_left+shifts[i].x,y=b.layout_top+shifts[i].y,w=seed_blocks[i].layout_width,h=seed_blocks[i].layout_height,turn=seeds[i] or 0}
  end
  local geometry,wires={},{}
  local vectors={[0]={0,-1},[4]={1,0},[8]={0,1},[12]={-1,0}}
  for i,b in ipairs(blocks) do
    geometry[i]={}
    for turn=0,3 do
      local g={stubs={},inputs={},outputs={},fluids={},corridors={}};geometry[i][turn]=g
      local function point(p,d,lead)
        local x,y=p.x-b.layout_left+0.5,p.y-b.layout_top+0.5
        local w,h=b.layout_width,b.layout_height
        for t=1,turn do x,y=h-y,x;w,h=h,w end
        local v=vectors[((d or 8)+turn*4)%16]
        return {x=x+v[1]*lead,y=y+v[2]*lead,d=((d or 8)+turn*4)%16}
      end
      local function stub(p,d,sign)
        for step=0,(approach or (flow_aware and 4 or 2)) do g.stubs[#g.stubs+1]=point(p,d,sign*step) end
        if flow_aware and not approach then
          local v=vectors[((d or 8)+turn*4)%16]
          for step=1,4 do for _,side in ipairs({-1,1}) do
            local q=point(p,d,sign*step);q.x=q.x+side*v[2];q.y=q.y-side*v[1]
            g.stubs[#g.stubs+1]=q
          end end
        end
      end
      if b.product_out then
        g.output=point(b.product_out,b.layout_output_dir,approach or 3)
        if not b.layout_output_ports or #b.layout_output_ports==0 then stub(b.product_out,b.layout_output_dir,1) end
      end
      for oi,p in ipairs(b.layout_output_ports or {}) do
        g.outputs[oi]=point(p,p.direction or b.layout_output_dir,approach or 3)
        stub(p,p.direction or b.layout_output_dir,1)
      end
      for ii,input in ipairs(b.inputs or {}) do
        local d=(b.layout_input_dirs or {})[ii] or input.direction
        g.inputs[ii]=point(input,d,-(approach or 3));stub(input,d,-1)
      end
      if approach then
        local faces,loads,bound_counts={},{},{}
        local function demand(side,name,rate,bound)
          faces[side]=true;loads[side]=loads[side] or {};loads[side][name]=(loads[side][name] or 0)+(rate or 0);if bound then bound_counts[side]=(bound_counts[side] or 0)+1 end
        end
        if b.layout_output_ports then for _,p in ipairs(b.layout_output_ports) do
          demand(((p.direction or b.layout_output_dir or 8)+turn*4)%16,p.product or 'output',p.rate,p.flow_edge or p.graph_terminal)
        end elseif b.product_out then
          local side=((b.layout_output_dir or 8)+turn*4)%16
          for _,p in ipairs((b.recipe_node or {}).products or {}) do demand(side,p.name,capacity.flow(p,b.recipe_node)) end
          faces[side]=true
        end
        for ii,p in ipairs(b.inputs or {}) do local rate=p.layout_rate
          if not rate then for _,v in ipairs((b.recipe_node or {}).ingredients or {}) do if v.name==p.ingredient then rate=capacity.flow(v,b.recipe_node);break end end end
          demand((((b.layout_input_dirs or {})[ii] or p.direction or 8)+turn*4+8)%16,p.ingredient or 'input',rate,p.flow_edge)
        end
        local w,h=b.layout_width,b.layout_height;if turn%2==1 then w,h=h,w end;g.clearance={}
        for side in pairs(faces) do
          local lanes=0;if b.layout_belt_capacity then for _,rate in pairs(loads[side] or {}) do lanes=lanes+math.ceil(rate/b.layout_belt_capacity-1e-9) end end
          local bound=bound_counts[side] or 0;local depth=math.max(approach,lanes,bound+(bound>1 and 1 or 0));g.clearance[side]=depth
          if side==0 then g.corridors[#g.corridors+1]={l=-1,t=-depth,r=w+1,b=0}
          elseif side==8 then g.corridors[#g.corridors+1]={l=-1,t=h,r=w+1,b=h+depth}
          elseif side==12 then g.corridors[#g.corridors+1]={l=-depth,t=-1,r=0,b=h+1}
          else g.corridors[#g.corridors+1]={l=w,t=-1,r=w+depth,b=h+1} end
        end
      end
      for pi,p in ipairs(b.layout_fluid_ports or {}) do g.fluids[pi]=point(p,p.dir,1);stub(p,p.dir,1) end
      for _,p in ipairs(b.layout_belt_guards or {}) do g.stubs[#g.stubs+1]=point(p,0,0) end
    end
  end
  if flow_aware then
    local affinity={}
    for i,b in ipairs(blocks) do local a=rects[i];local g=geometry[i][a.turn];local q={recipe_node=b.recipe_node,inputs={},layout_output_ports={},layout_fluid_ports={}}
      if g.output then q.product_out={x=a.x+g.output.x,y=a.y+g.output.y} end
      for j,p in ipairs(b.layout_output_ports or {}) do local point=g.outputs[j];local v={};for k,x in pairs(p) do v[k]=x end;v.x=a.x+point.x;v.y=a.y+point.y;q.layout_output_ports[j]=v end
      for j,p in ipairs(b.inputs or {}) do local point=g.inputs[j];q.inputs[j]={x=a.x+point.x,y=a.y+point.y,ingredient=p.ingredient,flow_edge=p.flow_edge,graph_rate=p.graph_rate,layout_rate=p.layout_rate} end
      for j,p in ipairs(b.layout_fluid_ports or{})do local point=g.fluids[j];local v={};for k,x in pairs(p)do v[k]=x end;v.x=a.x+point.x;v.y=a.y+point.y;q.layout_fluid_ports[j]=v end
      affinity[i]=q
    end
    wires=flow_layout.wires(affinity)
    for _,wire in ipairs(flow_layout.fluid_wires(affinity))do wires[#wires+1]=wire end
  else
  for i,a in ipairs(blocks) do for j,b in ipairs(blocks) do if i~=j and a.product_out then
    for _,name in ipairs(a.products or {}) do for ii,input in ipairs(b.inputs or {}) do
      if name==input.ingredient then wires[#wires+1]={source=i,target=j,input=ii} end
    end end
  end end end
  end
  return {rects=rects,shifts=shifts,geometry=geometry,wires=wires,boundary=boundary}
  end,true)
  work.section_boundary()
  if staged and #prepared.wires>0 then
    local proposal=work.operation('consumer-stages',nil,{blocks=blocks,geometry=prepared.geometry,wires=prepared.wires,rects=prepared.rects,gap=gap,ratio=ratio,boundary=prepared.boundary},true)
    if proposal then return proposal end
  end
  if staged then
    -- The provisional coordinate origin is not a valid placement seed.
    return M.dense(blocks,gap,factor,align_ports,ratio,thorough,boundary_side,flow_aware,approach,initial,compact_groups,false)
  end
  local state=work.fork('dense-rectangles',{rects=prepared.rects,shifts=prepared.shifts})
  local rects,shifts=state.rects,state.shifts
  local geometry,wires,boundary=prepared.geometry,prepared.wires,prepared.boundary
  for sweep=1,(thorough and 5 or 3) do
    local changed=false
    for k=1,#rects do
      local i=sweep%2==1 and k or (#rects-k+1)
      local original={x=rects[i].x,y=rects[i].y,turn=rects[i].turn}
      -- Only the three scalar fields are read below. A mutable result would
      -- force a copy and a builder replay after every block of every sweep.
      local placement=work.operation('dense-block',nil,{rects=rects,blocks=blocks,geometry=geometry,wires=wires,i=i,gap=gap,align_ports=align_ports,approach=approach,ratio=ratio,axis_limit=not thorough and 16 or nil,boundary=boundary},true)
      local a=rects[i]
      changed=changed or placement.x~=original.x or placement.y~=original.y or placement.turn~=original.turn
      a.x=placement.x;a.y=placement.y;a.turn=placement.turn
      a.w=a.turn%2==0 and blocks[i].layout_width or blocks[i].layout_height;a.h=a.turn%2==0 and blocks[i].layout_height or blocks[i].layout_width
    end
    if not changed then break end
  end
  if flow_aware and not approach and gap==2 and #rects>=3 and #rects<=96 then
    for _=1,2 do if not exchange(rects,blocks,geometry,wires,boundary) then break end end
  end
  if compact_groups==true and flow_aware and not approach and gap==2 and #rects>=10 and #rects<=96 and not ratio then
    compact_rows(rects,geometry,wires,gap)
  end
  if (approach or gap>=3) and flow_aware and not ratio and #rects>=3 and #rects<=96 then shorten_links(rects,geometry,wires,gap,true) end
  if compact_groups=="local" and flow_aware and not ratio and #rects<=96 then shorten_links(rects,geometry,wires,gap) end
  if flow_aware and not approach and not ratio and #rects<=96 then
    for _,b in ipairs(blocks) do if b.pool_container then
      shorten_links(rects,geometry,wires,gap,true,blocks,boundary)
      break
    end end
  end
  local left,top=math.huge,math.huge
  for _,a in ipairs(rects) do left=math.min(left,a.x);top=math.min(top,a.y) end
  for i,b in ipairs(blocks) do shifts[i]={x=rects[i].x-left-b.layout_left,y=rects[i].y-top-b.layout_top,turn=rects[i].turn} end
  return shifts
 end)
end
return M
