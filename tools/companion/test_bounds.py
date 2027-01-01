"""Run from the repository root with Lupa installed."""
from lupa.luajit21 import LuaRuntime

LuaRuntime().execute("""
local shape=require('layout_shape')
prototypes={entity={machine={tile_width=4,tile_height=2},belt={tile_width=1,tile_height=1}}}
local entities={{name='machine',direction=4,position={x=-1,y=0}},
                {name='belt',position={x=4.5,y=2.5}}}
local w,h=shape.size(entities)
assert(w==7 and h==5)
assert(not shape.limited({}) and not shape.limited({max_width=0,max_height=0}))
assert(shape.excess({max_width=7,max_height=5},w,h)==0)
assert(shape.excess({max_width=6},w,h)==1)
assert(shape.excess({max_height=4},w,h)==1)
local s={max_width=5,max_height=7,input_side=0,layout_shape='square'}
assert(shape.before_rotation(entities,s)==0)
assert(shape.ratio(s)==7/5)
s.link_mode='independent'
assert(shape.before_rotation(entities,s)==2)
""")
print('Blueprint size tests passed')
