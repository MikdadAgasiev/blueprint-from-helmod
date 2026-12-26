-- Surface restrictions are separate from research and transport throughput.
local M={}
local function layers(mask)return mask and (mask.layers or mask)or{}end
local function overlaps(a,b)
 for name in pairs(layers(a))do if layers(b)[name]then return true end end
 return false
end
function M.conditions(prototype,context)
 if not prototype or not context then return true end
 if not context.ignore_conditions then
  for _,c in pairs(prototype.surface_conditions or{})do local value=context.properties[c.property]
   if value~=nil and ((c.min and value<c.min)or(c.max and value>c.max))then return false end
  end
 end
 return true
end
function M.allowed(prototype,context)
 if not prototype or not context then return true end
 if not M.conditions(prototype,context)then return false end
 if overlaps(prototype.collision_mask,context.forbidden_layers)then return false end
 for _,rule in pairs(prototype.tile_buildability_rules or{})do
  if overlaps(rule.colliding_tiles,context.forbidden_layers)then return false end
 end
 return true
end
function M.context(surface)
 if not surface then return end
 local space=surface.platform~=nil;local ship=surface.name:match('^spaceship%-%d+$')~=nil
 if remote and remote.interfaces['space-exploration']then
  local api=remote.interfaces['space-exploration']
  if api.get_zone_from_surface_index and api.get_zone_is_space then
   local zone=remote.call('space-exploration','get_zone_from_surface_index',{surface_index=surface.index})
   if zone then space=remote.call('space-exploration','get_zone_is_space',{zone_index=zone.index})end
  end
 end
 space=space or ship
 local floor=prototypes.tile[ship and 'se-spaceship-floor'or(space and 'se-space-platform-plating'or'grass-1')]
 local opposite=prototypes.tile[space and 'grass-1'or'se-space-platform-plating']
 local forbidden={}
 if floor and opposite then for name in pairs(layers(floor.collision_mask))do
  if not layers(opposite.collision_mask)[name]then forbidden[name]=true end
 end end
 local properties={}
 for name in pairs(prototypes.surface_property or{})do properties[name]=surface.get_property(name)end
 return {index=surface.index,name=surface.name,space=space,properties=properties,forbidden_layers=forbidden,ignore_conditions=surface.ignore_surface_conditions}
end
function M.resolve(settings,player)
 local index=settings.resolved_surface_index or settings.target_surface_index
 if not index or index==0 or index==-1 then index=player and player.surface.index or'nauvis'end
 return game.get_surface(index)
end
function M.settings(settings,surface,items)
 local result={};for k,v in pairs(settings)do result[k]=v end
 result.resolved_surface_index=surface.index;result.target_surface_name=surface.name;result.entity_blacklist={}
 for name,value in pairs(settings.entity_blacklist or{})do result.entity_blacklist[name]=value end
 local context=M.context(surface)
 for _,name in pairs(items)do if not M.allowed(prototypes.entity[name],context)then result.entity_blacklist[name]=true end end
 return result,context
end
function M.check(recipes,context)
 for _,r in ipairs(recipes)do local name=(r.factory or{}).name
  if name and not M.allowed(prototypes.entity[name],context)then return {'bfh.surface-entity',{'entity-name.'..name},context.name}end
  if not M.conditions(prototypes.recipe[r.name],context)then return {'bfh.surface-recipe',{'recipe-name.'..r.name},context.name}end
 end
end
-- Existing unpinned saves use 0. A specific surface or -1 (stay here)
-- must never be overridden, including when a job resumes.
function M.choose(settings,player,recipes)
 local current=M.resolve(settings,player)
 if not current or settings.resolved_surface_index or (settings.target_surface_index or 0)~=0 then return current end
 if not M.check(recipes,M.context(current)) then return current end
 local orbit=(current.name..' Orbit'):lower()
 local candidates={}
 for _,s in pairs(game.surfaces) do
  if s.index~=current.index and not player.force.get_surface_hidden(s) then
   candidates[#candidates+1]=s
  end
 end
 local function rank(s)
  if s.name:lower()==orbit then return 0 end
  return s.index
 end
 table.sort(candidates,function(a,b)return rank(a)<rank(b)end)
 for _,s in ipairs(candidates) do
  if not M.check(recipes,M.context(s)) then return s end
 end
 return nil,{'bfh.surface-no-match'}
end
return M
