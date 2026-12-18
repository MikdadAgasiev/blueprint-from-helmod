-- Research, surface compatibility and user exclusions are distinct checks.
local M={}
local kinds={'transport-belt','underground-belt','splitter'}
local capacity=require('capacity')
local surface=require('surface_compat')
-- SE allows its orbital logistics on land. Keep these out of the automatic
-- catalog on planets without altering manual choices or saved exclusions.
function M.ground_catalog(items,excluded,context)
 if not context or context.space then return items end
 local result={}
 for item,name in pairs(items) do
  local p=prototypes.entity[name]
  local orbital=name:find('^se%-space%-') or name:find('^se%-deep%-space%-')
    or name:find('%-se%-space%-') or name:find('%-se%-deep%-space%-')
  if orbital and p and (p.type=='transport-belt' or p.type=='underground-belt'
    or p.type=='splitter' or p.type=='loader-1x1' or p.type=='loader') then
   excluded[name]=true
  else result[item]=name end
 end
 return result
end
-- Upgrade isolated slow pieces only. Never slow a feeder or touch a tunnel.
function M.match_stubs(entities,belts)
 local allowed,grid={},{}
 for _,name in ipairs(belts) do allowed[name]=true end
 local function at(x,y) return grid[x] and grid[x][y] end
 local function ahead(e)
  local d=e.direction or 0
  return at(e.position.x+(d==4 and 1 or d==12 and -1 or 0),
            e.position.y+(d==8 and 1 or d==0 and -1 or 0))
 end
 for _,e in ipairs(entities) do
  local p=e.position
  grid[p.x]=grid[p.x] or {};grid[p.x][p.y]=e
 end
 local changes={}
 for _,e in ipairs(entities) do
  if allowed[e.name] then
   local t=ahead(e)
   if t and allowed[t.name] and t.name~=e.name and not t.control_behavior
     and capacity.belt(t.name)<capacity.belt(e.name) and t.quality==e.quality then
    local next_tile=ahead(t)
    if not next_tile or next_tile.name==e.name then changes[t]=e.name end
   end
  end
 end
 for e,name in pairs(changes) do e.name=name end
end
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
