-- Direct construction of compact solid blocks. No placeholder inserters.
local M={}
local equipment=require('helmod_equipment')
local beacons=require('beacons')
local transfer=require('transfer')
local capacity=require('capacity')
function M.build(r,settings,name,count,ox,oy,en,list,catalog,force,header,beacon_width)
 if settings.transfer_mode~='loaders' and settings.transfer_mode~='auto' then return end
 local proto=prototypes.entity[name];local W,H=proto.tile_width,proto.tile_height
 if W<2 or H<2 then return end
 local ingredients,products={},{}
 for _,v in ipairs(r.ingredients or {}) do if v.type=='fluid' then return end;ingredients[#ingredients+1]=v end
 for _,v in ipairs(r.products or {}) do if v.type=='fluid' then return end;products[#products+1]=v.name end
 if #ingredients<1 or #ingredients>2 or #products~=1 then return end
 if #ingredients==2 and count>1 then for _,v in ipairs(ingredients) do if capacity.flow(v,r)*math.ceil(count/2)/count>capacity.belt(settings.belt_in)/2+1e-8 then return end end end
 local function choose(belt,names,side,arm,required)
  local demand=required or 0
  if not required then for _,v in ipairs(side=='input' and ingredients or r.products) do demand=demand+capacity.flow(v,r)/count end end
  return transfer.single_device(settings,catalog,force,belt,names,side,arm,demand)
 end
 if count==1 then
  local devices,names={},{};local any_loader=false
  for i,v in ipairs(ingredients) do
   local n,loader=choose(settings.belt_in,{v.name},'input',settings.inserter_in,capacity.flow(v,r))
   if not n then return end;devices[i]={name=n,loader=loader};names[i]=v.name;any_loader=any_loader or loader
  end
  local output,loader=choose(settings.belt_out,products,'output',settings.inserter_out)
  if not output or not (any_loader or loader) then return end
  local my=#ingredients==2 and 2 or 0;local sy=my+H-1;local width=W+4
  local function add(n,x,y,w,h,d,extra)
   local e={entity_number=en,name=n,position={x=ox+x+w/2,y=oy+y+h/2},direction=d or 0};en=en+1
   for k,v in pairs(extra or {}) do e[k]=v end;list[#list+1]=e
  end
  add(name,2,my,W,H,0,{recipe=r.name})
  add(settings.belt_in,0,sy,1,1,4)
  add(devices[1].name,1,sy,1,1,devices[1].loader and 4 or 12,devices[1].loader and {type='input'} or nil)
  local inputs={{x=ox,y=oy+sy,ingredient=names[1],direction=4}}
  if devices[2] then
   local x=2+math.floor(W/2)
   add(settings.belt_in,x,0,1,1,8)
   add(devices[2].name,x,1,1,1,devices[2].loader and 8 or 0,devices[2].loader and {type='input'} or nil)
   inputs[2]={x=ox+x,y=oy,ingredient=names[2],direction=8}
  end
  add(output,W+2,sy,1,1,loader and 4 or 12,loader and {type='output'} or nil)
  add(settings.belt_out,W+3,sy,1,1,4)
  return en,my+H,{offset_x=ox,offset_y=oy,width=width,height=my+H,ingredients=names,products=products,inputs=inputs,product_out={x=ox+W+3,y=oy+sy,direction=4},direct_equipment=true,is_single_assembler_block=true}
 end
 local names={};for _,v in ipairs(ingredients) do names[#names+1]=v.name end
 local input,il=choose(settings.belt_in,names,'input',settings.inserter_in)
 local output,ol=choose(settings.belt_out,products,'output',settings.inserter_out)
 if not input or not output then return end
 local splitter
 for _,n in ipairs(catalog.splitters) do if prototypes.entity[n].belt_speed>=prototypes.entity[settings.belt_in].belt_speed and (not splitter or prototypes.entity[n].belt_speed<prototypes.entity[splitter].belt_speed) then splitter=n end end
 if not splitter then return end
 -- A single contiguous machine bank avoids the empty centre of a paired
 -- block when all required material fits on its one-sided transfer lanes.
 -- A 2x2 loader tap needs the header row; ordinary and taller banks do not.
 local single_top=(il and H==2) and 1 or 0
 local single_width=W+(#ingredients==2 and 5 or 4)+(il and 1 or 0)
 local paired_width=2*W+9
 local paired_top=#ingredients==1 and 3 or math.max(3,6-H)
 local single_height=single_top+count*H
 local paired_height=paired_top+math.ceil(count/2)*H
 local single_area=single_width*single_height
 local single_fits=single_area<paired_width*(paired_height+1)
 if settings.link_mode=='independent' and single_height>paired_height+1 then single_fits=false end
 local out_rate=0;for _,v in ipairs(r.products) do out_rate=out_rate+capacity.flow(v,r) end
 if out_rate>capacity.belt(settings.belt_out)/2+1e-8 then single_fits=false end
 for _,v in ipairs(ingredients) do if capacity.flow(v,r)>capacity.belt(settings.belt_in)/(#ingredients==2 and 2 or 1)+1e-8 then single_fits=false end end
 -- Arms pick directly from both outer belts. Only loader taps need branches.
 -- A shorter collector may justify up to 10% extra area if transport also shrinks.
 local compact=false
 if not il and not beacon_width and out_rate<=capacity.belt(settings.belt_out)/2+1e-8 then
  local width=paired_width-2
  local mixed=#ingredients==2
  local header_tiles=width+(mixed and 8 or 2)+2*(paired_top-3)
  local saved_tiles=math.floor(count/2)*H+(mixed and 2 or 0)-header_tiles
  compact=math.max(width,paired_height)<single_height and
   (width*paired_height<=single_area or (saved_tiles>0 and width*paired_height<=single_area*1.1))
  if settings.worker_pack and count%2==0 and count>=4 and width*paired_height<=single_area*1.1 and saved_tiles>0 then compact=true end
  if compact then single_fits=false end
 end
 if single_fits and not beacon_width then
  local trunk=#ingredients==2 and 1 or 0;local mx=trunk+(il and 3 or 2);local outx=mx+W+1
  local height=single_top+count*H
  local function add(n,x,y,w,h,d,extra)
   local e={entity_number=en,name=n,position={x=ox+x+w/2,y=oy+y+h/2},direction=d or 0};en=en+1
   for k,v in pairs(extra or {}) do e[k]=v end;list[#list+1]=e
  end
  local inputs
  if #ingredients==2 then
   add(settings.belt_in,0,0,1,1,4);add(settings.belt_in,1,0,1,1,8);add(settings.belt_in,2,0,1,1,12)
   inputs={{x=ox,y=oy,ingredient=names[1],direction=4},{x=ox+2,y=oy,ingredient=names[2],direction=12}}
  else inputs={{x=ox,y=oy,ingredient=names[1],direction=8}};if single_top>0 then add(settings.belt_in,0,0,1,1,8) end end
  for row=0,count-1 do local y=single_top+row*H;local feed=y+H-1
   add(name,mx,y,W,H,0,{recipe=r.name})
   for yy=y,feed do
    if il and row<count-1 and yy==feed-1 then add(splitter,trunk,yy,2,1,8)
    -- The mixed-feed header already owns the trunk cell at y=0.
    elseif not (#ingredients==2 and yy==0) then add(settings.belt_in,trunk,yy,1,1,il and row==count-1 and yy==feed and 4 or 8) end
   end
   if il then add(settings.belt_in,trunk+1,feed,1,1,4) end
   add(input,mx-1,feed,1,1,il and 4 or 12,il and {type='input'} or nil)
   add(output,mx+W,feed,1,1,ol and 4 or 12,ol and {type='output'} or nil)
  end
  for y=single_top+H-1,height-1 do add(settings.belt_out,outx,y,1,1,8) end
  return en,height,{offset_x=ox,offset_y=oy,width=single_width,height=height,ingredients=names,products=products,inputs=inputs,product_out={x=ox+outx,y=oy+height-1,direction=8},direct_equipment=true,single_bank=true}
 end
 if not (compact or il or ol or beacon_width) then return end
 local outgoing=0;for _,v in ipairs(r.products) do outgoing=outgoing+capacity.flow(v,r) end
 local balance=count%2==1 and outgoing*math.ceil(count/2)/count>capacity.belt(settings.belt_out)/2+1e-8
 if balance and beacon_width then return end
 local output_splitter,output_ug
 if balance then
  output_ug=settings.belt_out:gsub('transport%-belt','underground-belt')
  local p=prototypes.entity[output_ug]
  if not p or p.type~='underground-belt' or p.belt_speed<prototypes.entity[settings.belt_out].belt_speed or p.max_underground_distance<2 then return end
  for _,n in ipairs(catalog.splitters) do if prototypes.entity[n].belt_speed>=prototypes.entity[settings.belt_out].belt_speed and (not output_splitter or prototypes.entity[n].belt_speed<prototypes.entity[output_splitter].belt_speed) then output_splitter=n end end
  if not output_splitter then return end
 end
 -- Two facing banks leave a central bay for the beacon. The collectors
 -- run beside the bay and merge below the last machines.
 local width=paired_width-(compact and 2 or 0)+(beacon_width and beacon_width+1 or 0);local rows=math.ceil(count/2);local top=#ingredients==1 and 3 or math.max(3,6-H)
 local function add(n,x,y,w,h,d,extra)
  local e={entity_number=en,name=n,position={x=ox+x+w/2,y=oy+y+h/2},direction=d or 0};en=en+1
  for k,v in pairs(extra or {}) do e[k]=v end;list[#list+1]=e
 end
 en=header(#ingredients,width,settings.belt_in,ox,oy,en,list)
 -- Header's last feeder cells are at y=2. Extend them to the body.
 for y=3,top-1 do add(settings.belt_in,0,y,1,1,8);add(settings.belt_in,width-1,y,1,1,8) end
 local center=math.floor(width/2)
 if not beacon_width then
 for y=top+H-1,top+rows*H-(balance and 0 or 1) do add(settings.belt_out,center,y,1,1,8) end
 end
 for side=0,1 do
  local machines=side==0 and math.ceil(count/2) or math.floor(count/2)
  local outer=side==0 and 0 or width-1;local branch=side==0 and 1 or width-2
  local inset=compact and 1 or 2
  local loading=side==0 and inset or width-1-inset;local mx=side==0 and loading+1 or loading-W
  local unloading=side==0 and mx+W or mx-1
  local flow=side==0 and 4 or 12
  for row=0,machines-1 do
   local y=top+row*H;local feed=y+H-1
   add(name,mx,y,W,H,0,{recipe=r.name})
   for yy=y,feed do
    if compact then add(settings.belt_in,outer,yy,1,1,8)
    elseif row<machines-1 and yy==feed-1 then add(splitter,side==0 and outer or branch,yy,2,1,8)
    else add(settings.belt_in,outer,yy,1,1,row==machines-1 and yy==feed and flow or 8) end
   end
   if not compact then add(settings.belt_in,branch,feed,1,1,flow) end
   add(input,loading,feed,1,1,il and flow or (flow+8)%16,il and {type='input'} or nil)
   if not (balance and side==0 and row==rows-1) then add(output,unloading,feed,1,1,ol and flow or (flow+8)%16,ol and {type='output'} or nil) end
  end
  if beacon_width then
   local collector=unloading+(side==0 and 1 or -1)
   for y=top+H-1,top+rows*H-1 do add(settings.belt_out,collector,y,1,1,8) end
   if side==0 then
    for x=collector,center-1 do add(settings.belt_out,x,top+rows*H,1,1,4) end
   else
    for x=center+1,collector do add(settings.belt_out,x,top+rows*H,1,1,12) end
   end
  end
 end
 local inputs={};local split=math.floor((width-1)/2)-1
 for i,n in ipairs(names) do inputs[i]={x=ox+split+(i-1)*2,y=oy,ingredient=n} end
 -- The last unloading row is already a real outlet; no trailing row is needed.
 local bottom=top+rows*H-(balance and 0 or 1)
 if beacon_width then
  bottom=top+rows*H
  add(settings.belt_out,center,bottom,1,1,8)
  bottom=bottom+1
  add(settings.belt_out,center,bottom,1,1,8)
 elseif balance then
  local y=bottom-1;local x=W+2
  add(output,x,y+1,1,1,ol and 8 or 0,ol and {type='output'} or nil)
  add(settings.belt_out,x,y+2,1,1,8)
  add(output_splitter,x,y+3,2,1,8)
  add(settings.belt_out,x,y+4,1,1,8)
  add(settings.belt_out,x+1,y+4,1,1,4)
  add(settings.belt_out,x,y+5,1,1,4)
  add(output_ug,x+1,y+5,1,1,4,{type='input'})
  add(output_ug,x+3,y+5,1,1,4,{type='output'})
  add(settings.belt_out,x+4,y+5,1,1,0)
  add(settings.belt_out,x+4,y+4,1,1,12)
  add(settings.belt_out,x+3,y+4,1,1,12)
  for yy=y+2,y+6 do add(settings.belt_out,center,yy,1,1,8) end
  bottom=y+6
 end
 return en,bottom+1,{offset_x=ox,offset_y=oy,width=width,height=bottom+1,ingredients=names,products=products,inputs=inputs,product_out={x=ox+center,y=oy+bottom},direct_equipment=true}
end
-- Pair only exclusive, balanced one-machine recipes. The two outside
-- inputs remain separate, even when both machines need the same item.
function M.pairs_for(rows,settings,catalog,force)
 local result={}
 if settings.link_mode=='independent' or (settings.transfer_mode~='auto' and settings.transfer_mode~='faster') then return result end
 local suppliers,users={},{}
 for _,r in ipairs(rows) do
  for _,v in ipairs(r.products or {}) do suppliers[v.name]=(suppliers[v.name] or 0)+1 end
  for _,v in ipairs(r.ingredients or {}) do users[v.name]=(users[v.name] or 0)+1 end
 end
 local function simple(r)
  local f=r.factory or {};local p=prototypes.entity[f.name]
  if not p or p.type~='assembling-machine' or p.tile_width~=3 or p.tile_height~=3
   or not f.count or f.count<=0 or f.count>(settings.worker_fan and 2 or 1) or #(r.products or {})~=1
   or (r.quality or 'normal')~='normal' or beacons.has(r) then return false end
  for _,side in ipairs({r.ingredients,r.products}) do for _,v in ipairs(side) do
   if v.type=='fluid' or (v.quality or 'normal')~='normal' or not capacity.explicit_flow(v,r) or capacity.flow(v,r)<=0 then return false end
  end end
  return true
 end
 local function device(item,recipe,side)
  local input=side=='input'
  local belt=input and settings.belt_in or settings.belt_out
  local rate=capacity.flow(item,recipe)
  if rate>capacity.belt(belt)/2 then return end
  local n,loader=transfer.single_device(settings,catalog,force,belt,{item.name},side,input and settings.inserter_in or settings.inserter_out,rate)
  if n and not loader and catalog.available[n] then
   -- Explicit long-reach inserters cannot use this one-tile gap.
   for _,standard in ipairs(catalog.inserters) do if n==standard then return n end end
  end
 end
 local candidates={}
 for i,r in ipairs(rows) do
  if (#(r.ingredients or {})==1 or (settings.worker_pack and #(r.ingredients or {})==2)) and simple(r) then candidates[r.products[1].name]=i end
 end
 for j,b in ipairs(rows) do
  if not result[j] and #(b.ingredients or {})>=1 and #b.ingredients<=2 and simple(b) then
   for k,v in ipairs(b.ingredients) do
    local i=candidates[v.name];local a=rows[i]
    if i and i~=j and not result[i] and suppliers[v.name]==1 and users[v.name]==1
      and (a.factory.count<=1 or b.factory.count<=1)
      and (a.factory.count<=1 or #a.ingredients==1)
      and (b.factory.count<=1 or #a.ingredients==1)
      and a.name~=b.name and a.ingredients[1].name~=b.products[1].name
      and (not a.ingredients[2] or a.ingredients[2].name~=b.products[1].name)
      and math.abs(capacity.flow(a.products[1],a)-capacity.flow(v,b))<=1e-8*capacity.flow(v,b) then
     local other=b.ingredients[3-k]
     local feed=device(a.ingredients[1],a,'input')
     local extra=a.ingredients[2] and device(a.ingredients[2],a,'input')
     local second=other and device(other,b,'input')
     local out=device(b.products[1],b,'output')
     local arm=device(v,b,'input')
     if feed and out and arm and (not a.ingredients[2] or extra) and (not other or second) then
      result[i]={a=a,b=b,feed=feed,extra=extra,second=second,out=out,arm=arm,other=other}
      result[j]=true;break
     end
    end
   end
  end
 end
 return result
end

-- Two staggered 3x3 rows overlap the single machine by one tile each.
-- Each transfer has a separate arm; only external flows use belts.
local function fan(pair,s,en,oy,list)
 local a,b=pair.a,pair.b
 local two=a.factory.count>1
 local ids,inputs,names,ingredients={},{},{},{}
 local first=#list+1
 local shared=not two and pair.second and pair.other.name==a.ingredients[1].name and
  capacity.flow(pair.other,b)+capacity.flow(a.ingredients[1],a)<=capacity.belt(s.belt_in)/2
 local top=pair.second and (two and 1 or 2) or 0
 local function put(name,x,y,d,r)
  local half=r and 1.5 or .5
  local e={entity_number=en,name=name,position={x=x+half,y=oy+top+y+half},direction=d}
  if r then
   e.recipe=r.name;equipment.apply(e,r.factory,r.name)
   ids[#ids+1]=en
  end
  list[#list+1]=e;en=en+1
 end
 local function inlet(v,r,x,y,d,n)
  local rate=capacity.flow(v,r)
  inputs[#inputs+1]={ingredient=v.name,x=x,y=oy+top+y,direction=d,layout_rate=rate/n}
  if n==1 or y<0 then
   names[#names+1]=v.name
   ingredients[#ingredients+1]={name=v.name,type='item',count=rate}
  end
 end
 local function bank(r,x,double,arm,ax)
  if double then
   for _,y in ipairs({0,3}) do put(r.factory.name,x,y,0,r);put(arm,ax,y+1,12) end
  else put(r.factory.name,x,1,0,r);put(arm,ax,2,12) end
 end
 bank(a,2,two,pair.feed,1)
 bank(b,6,not two,pair.out,9)
 put(pair.arm,5,1,12);put(pair.arm,5,3,12)
 if two then
  for y=1,4 do put(s.belt_in,0,y,8) end
  put(s.belt_out,10,2,4)
  inlet(a.ingredients[1],a,0,1,8,1)
 else
  if not shared then put(s.belt_in,0,2,4) end
  for y=1,4 do put(s.belt_out,10,y,8) end
  if shared then
   for x=7,1,-1 do put(s.belt_in,x,-2,12) end
   for y=-2,6 do put(s.belt_in,0,y,8) end
   for x=0,7 do put(s.belt_in,x,7,4) end
   inlet(a.ingredients[1],a,7,-2,12,1)
   inputs[1].layout_rate=inputs[1].layout_rate+capacity.flow(pair.other,b)
   ingredients[1].count=inputs[1].layout_rate
  else inlet(a.ingredients[1],a,0,2,4,1) end
 end
 if shared then
  put(pair.second,7,-1,0);put(pair.second,7,6,8)
 elseif pair.second then
  local y=two and -1 or -2
  put(s.belt_in,7,y,8);put(pair.second,7,y+1,0)
  inlet(pair.other,b,7,y,8,two and 1 or 2)
  if not two then
   put(s.belt_in,7,7,0);put(pair.second,7,6,8)
   inlet(pair.other,b,7,7,0,2)
  end
 end
 local product=b.products[1]
 local recipe={name=b.name,factory=b.factory,base_time=1,ingredients=ingredients,
  products={{name=product.name,type='item',count=capacity.flow(product,b)}}}
 return en,{offset_x=0,offset_y=oy,width=11,height=6+top+((not two and pair.second) and 2 or 0),
  entity_first=first,entity_last=#list,machine_ids=ids,direct_pair={source=a.name,target=b.name,item=a.products[1].name},
  layout_belt_capacity=math.min(capacity.belt(s.belt_in),capacity.belt(s.belt_out)),
  recipe_node=recipe,ingredients=names,products={product.name},inputs=inputs,fluid_inputs={},fluid_outputs={},
  product_out={x=10,y=oy+top+(two and 2 or 4),direction=two and 4 or 8},direct_equipment=true}
end

function M.build_pair(pair,settings,en,oy,list)
 local a,b=pair.a,pair.b
 if a.factory.count>1 or b.factory.count>1 then return fan(pair,settings,en,oy,list) end
 local first=#list+1
 local top=(pair.extra or pair.second) and 2 or 0
 local y=top+1
 local function add(name,x,row,d,recipe)
  local size=recipe and 3 or 1
  local e={entity_number=en,name=name,position={x=x+size/2,y=oy+row+size/2},direction=d}
  if recipe then
   e.recipe=recipe.name
   equipment.apply(e,recipe.factory,recipe.name)
  end
  list[#list+1]=e;en=en+1
  return e.entity_number
 end
 local left=add(a.factory.name,2,top,0,a)
 local right=add(b.factory.name,6,top,0,b)
 add(settings.belt_in,0,y,4);add(pair.feed,1,y,12)
 add(pair.arm,5,y,12)
 add(pair.out,9,y,12);add(settings.belt_out,10,y,4)
 local names,inputs,ingredients={},{},{}
 local function input(item,r,x,row,d)
  local rate=capacity.flow(item,r)
  names[#names+1]=item.name
  inputs[#inputs+1]={ingredient=item.name,x=x,y=oy+row,direction=d,layout_rate=rate}
  ingredients[#ingredients+1]={name=item.name,type='item',count=rate}
 end
 input(a.ingredients[1],a,0,y,4)
 if pair.extra then
  add(settings.belt_in,3,0,8);add(pair.extra,3,1,0)
  input(a.ingredients[2],a,3,0,8)
 end
 if pair.second then
  add(settings.belt_in,7,0,8);add(pair.second,7,1,0)
  input(pair.other,b,7,0,8)
 end
 local product=b.products[1]
 local recipe={name=b.name,factory=b.factory,base_time=1,ingredients=ingredients,
  products={{name=product.name,type='item',count=capacity.flow(product,b)}}}
 return en,{offset_x=0,offset_y=oy,width=11,height=top+3,entity_first=first,entity_last=#list,
  machine_ids={left,right},direct_pair={source=a.name,target=b.name,item=a.products[1].name},
  layout_belt_capacity=math.min(capacity.belt(settings.belt_in),capacity.belt(settings.belt_out)),
  recipe_node=recipe,ingredients=names,products={product.name},inputs=inputs,fluid_inputs={},fluid_outputs={},
  product_out={x=10,y=oy+y,direction=4},direct_equipment=true}
end
return M
