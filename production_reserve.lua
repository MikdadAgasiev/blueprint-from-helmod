local capacity=require('capacity')
local M={}
local work=require('generation_work')
local resources=require('resources')
function M.percent(value)
 if value=="consumers" then return value end
 value=tonumber(value) or 0
 return (value==5 or value==10 or value==20) and value or 0
end
local function key(item)return (item.type or 'item')..'/'..resources.key(item.name,item.quality) end
function M.apply(recipes,value)
 local percent=M.percent(value)
 if percent=="consumers" then return M.by_consumers(recipes) end
 local out=work.copy(recipes)
 if percent==0 then return out end
 local consumers={}
 for i,r in ipairs(recipes) do for _,item in pairs(r.ingredients or {}) do
  local k=key(item);consumers[k]=consumers[k] or {};consumers[k][i]=true
 end end
 for i,r in ipairs(out) do
  local intermediate,has_products=true,false
  for _,item in pairs(r.products or {}) do
   has_products=true;local used=false
   for consumer in pairs(consumers[key(item)] or {}) do if consumer~=i then used=true;break end end
   if not used then intermediate=false;break end
  end
  -- Mixed terminal/intermediate coproducts stay unchanged: do not silently
  -- increase a final product or treat a recycling loop as external demand.
  if intermediate and has_products then
   local factor=1+percent/100
   r.factory=r.factory or {};r.factory.count=(tonumber(r.factory.count) or 1)*factor
   local per_craft=r.base_time and type(r.count)=='number'
   if type(r.count)=='number' then r.count=r.count*factor end
   for _,field in ipairs({'ingredients','products'}) do for _,item in pairs(r[field] or {}) do
    if type(item.count)=='number' then item.count=item.count*factor end
    if type(item.amount)=='number' and not per_craft then item.amount=item.amount*factor end
   end end
  end
 end
 return out
end
-- Aggregate demand before rounding. Split sources keep their Helmod shares.
-- A recipe in a recycling loop is left at its planned rate.
function M.by_consumers(recipes)
 local out=work.copy(recipes)
 local supply,demand,planned,waiting,producers,queue={},{},{},{},{},{}
 for i,r in ipairs(recipes)do
  waiting[i]=0
  for _,p in ipairs(r.products or {})do
   local k=key(p)
   supply[k]=(supply[k] or 0)+capacity.flow(p,r)
   producers[k]=producers[k] or {};table.insert(producers[k],i)
  end
 end
 for _,r in ipairs(recipes)do
  for _,v in ipairs(r.ingredients or {})do
   local k=key(v)
   planned[k]=(planned[k] or 0)+capacity.flow(v,r)
   for _,i in ipairs(producers[k] or {})do waiting[i]=waiting[i]+1 end
  end
 end
 for i,n in ipairs(waiting)do if n==0 then queue[#queue+1]=i end end
 local head=1
 while head<=#queue do
  local i=queue[head];head=head+1
  local r=recipes[i];local t=out[i]
  local machines=tonumber((r.factory or {}).count) or 0
  local factor=1
  for _,v in ipairs(r.products or {})do
   local k=key(v)
   if supply[k]>0 and (planned[k] or 0)>0 then
    local extra=math.max(0,(demand[k] or 0)-planned[k])
    factor=math.max(factor,1+extra/math.max(supply[k],planned[k]))
   end
  end
  if machines>0 then
   local active=machines*factor
   if active>=1 then
    factor=math.max(1,math.ceil(active-1e-8)/machines)
   elseif #(r.products or {})==1 then
    -- A single intermittent machine only replenishes the required batches.
    local rate=capacity.flow(r.products[1],r)*60
    if rate*factor>=.01 and rate*factor<1 then
     factor=math.min(1/machines,math.max(factor,math.ceil(rate*factor*100-1e-9)/(100*rate)))
    end
   end
   t.factory.count=machines*factor
   if t.factory.count>.5 and math.abs(t.factory.count-math.floor(t.factory.count+.5))<1e-8 then t.factory.count=math.floor(t.factory.count+.5) end
   if type(r.count)=='number' then t.count=r.count*factor end
   for _,side in ipairs({'products','ingredients'})do
    for j,v in ipairs(r[side] or {})do
     if capacity.explicit_flow(v,r)then t[side][j].count=capacity.flow(v,r)*(tonumber(r.base_time) or 1)*factor end
    end
   end
  end
  for _,v in ipairs(t.ingredients or {})do
   local k=key(v)
   demand[k]=(demand[k] or 0)+capacity.flow(v,t)
   for _,j in ipairs(producers[k] or {})do
    waiting[j]=waiting[j]-1
    if waiting[j]==0 then queue[#queue+1]=j end
   end
  end
 end
 return out
end
return M
