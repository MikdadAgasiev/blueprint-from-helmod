-- Research, surface compatibility and user exclusions are distinct checks.
local M={}
local kinds={'transport-belt','underground-belt','splitter'}
local capacity=require('capacity')
local surface=require('surface_compat')
function M.available(items,excluded,context,underground,splitter)
 local unlocked={};for _,name in pairs(items)do unlocked[name]=true end
 local belts,blocked,seen={},{},{}
 for name in pairs(unlocked)do local p=prototypes.entity[name]
  if p and p.type=='transport-belt'then
   local parts={name,underground(name),splitter(name)};local usable=true
   for i,kind in ipairs(kinds)do
    local part=parts[i]
    local proto=part and prototypes.entity[part]
    if not unlocked[part]or not proto or proto.type~=kind or capacity.belt(part)+1e-8<capacity.belt(name)or not surface.allowed(proto,context)then usable=false;break end
   end
   if usable then
    local allowed=true
    for _,part in ipairs(parts)do if excluded[part]then allowed=false;if not seen[part]then seen[part]=true;blocked[#blocked+1]=part end end end
    if allowed then belts[#belts+1]=name end
   end
  end
 end
 table.sort(belts,function(a,b)local x,y=capacity.belt(a),capacity.belt(b);if x~=y then return x<y end;return a<b end)
 table.sort(blocked)
 return belts,blocked
end
return M
