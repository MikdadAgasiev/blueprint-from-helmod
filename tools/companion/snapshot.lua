local compat=require('surface_compat')
local cached
return function(f,surface,options,recipes)
 local wanted={normal=true}
 local function collect(t)
  if type(t)~='table' then return end
  for k,v in pairs(t)do
   if (k=='quality' or k=='transport_quality') and type(v)=='string' then wanted[v]=true
   elseif type(v)=='table' then collect(v)end
  end
 end
 collect(recipes);wanted[options.transport_quality or 'normal']=true
 local d={context=compat.context(surface),force_name=f.name,quality={},game_settings={global={["mdrn-chute-direction"]=settings.global["mdrn-chute-direction"]},startup={["aai-loaders-mode"]=settings.startup["aai-loaders-mode"]}},utility_constants={default_pipeline_extent=prototypes.utility_constants.default_pipeline_extent},entity={},item={},recipe={},fluid={},enabled={},mods={},properties={},bonus=f.inserter_stack_size_bonus,bulk=f.bulk_inserter_capacity_bonus,stack=f.belt_stack_size_bonus,inventory=defines.inventory,wire=defines.wire_connector_id,behavior=defines.control_behavior}
 for k in pairs(wanted)do d.quality[k]={name=k,level=prototypes.quality[k].level,unlocked=f.is_quality_unlocked(k)}end
 for k,v in pairs(script.active_mods) do d.mods[k]=v end
 for k in pairs(prototypes.surface_property)do d.properties[k]=surface.get_property(k)end
 for k,v in pairs(f.recipes)do if v.enabled then d.enabled[k]=true end end
 for k in pairs(prototypes.fluid)do d.fluid[k]={name=k}end
 for k,p in pairs(prototypes.recipe)do if d.enabled[k] then d.recipe[k]={name=k,ingredients=p.ingredients,products=p.products,allowed_effects=p.allowed_effects,allowed_module_categories=p.allowed_module_categories,energy=p.energy,hidden=p.hidden}end end
 -- Only immutable prototype data is shared. Loading a save resets the cache.
 local grades={}
 for q in pairs(wanted)do grades[#grades+1]=q end
 table.sort(grades)
 local signature=table.concat(grades,'|')
 if not game.is_multiplayer() and cached and cached.signature==signature then
  d.entity=cached.entity;d.item=cached.item
  log('BFH worker reused equipment')
  return d
 end
 for k,p in pairs(prototypes.item)do d.item[k]={name=k,type=p.type,category=p.type=="module" and p.category or nil,stack_size=p.stack_size,group={name=p.group.name},subgroup={name=p.subgroup.name},hidden=p.hidden,place_result=p.place_result and {name=p.place_result.name},by_quality={},effects=p.type=='module' and p.get_module_effects('normal') or nil}
 if p.type=='module' then for q in pairs(wanted)do d.item[k].by_quality[q]=p.get_module_effects(q)end end
 end
 for k,p in pairs(prototypes.entity)do
 if p.items_to_place_this or p.type=='pipe' or p.type=='loader-1x1' then
 local t={name=k,type=p.type,group={name=p.group.name},subgroup={name=p.subgroup.name},electric_energy_source_prototype=p.electric_energy_source_prototype and {usage_priority=p.electric_energy_source_prototype.usage_priority},burner_prototype=p.burner_prototype and true}
 for key in ('filter_count bulk tile_width tile_height selection_box collision_box collision_mask surface_conditions hidden items_to_place_this belt_speed max_underground_distance inserter_drop_position inserter_pickup_position inserter_max_belt_stack_size inserter_stack_size_bonus uses_inserter_stack_size_bonus loader_wait_for_full_stack crafting_categories build_grid_size allowed_effects allowed_module_categories effect_receiver module_inventory_size'):gmatch('%S+')do pcall(function()t[key]=p[key]end)end
 t.by_quality={}
 for q in pairs(wanted)do
  local a={inventory={}}
  t.by_quality[q]=a
  for key in ('get_supply_area_distance get_max_wire_distance get_max_circuit_wire_distance get_pumping_speed get_crafting_speed get_inserter_extension_speed get_inserter_rotation_speed'):gmatch('%S+')do pcall(function()a[key]=p[key](q)end)end
  for _,kind in ipairs({'chest','crafter_modules','beacon_modules','lab_modules','mining_drill_modules','agricultural_tower_modules'})do
   local id=defines.inventory[kind]
   if id then pcall(function()a.inventory['i'..id]=p.get_inventory_size(id,q)end)end
  end
 end
 pcall(function()t.related_underground_belt={name=p.related_underground_belt.name}end)
 t.fluidbox_prototypes={}
 for i,b in pairs(p.fluidbox_prototypes or {})do t.fluidbox_prototypes[i]={production_type=b.production_type,pipe_connections=b.pipe_connections,filter=b.filter and {name=b.filter.name},index=i}end
 d.entity[k]=t
 end end
 cached={signature=signature,item=d.item,entity=d.entity}
 return d
end
