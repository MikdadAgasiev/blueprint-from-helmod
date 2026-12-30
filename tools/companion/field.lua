-- Only the external runtime can keep a transient index between route calls.
local new=require("table.new")
local maps=setmetatable({},{__mode='k'})
local function owners(cells)
 local rows=maps[cells]
 if rows then return rows end
 rows={}
 for k,v in pairs(cells) do
  local x,y=k:match("^(-?%d+),(-?%d+)$")
  if x then
   x,y=tonumber(x),tonumber(y)
   local row=rows[y]
   if not row then row={};rows[y]=row end
   row[x]=v
  end
 end
 maps[cells]=rows
 return rows
end

-- Preserve the original north/east/south/west order and stopping point.
return function(c,source,target,left,top,width,height,in_bounds)
 local rows=owners(c.block_cells)
 local access=c.port_access or {}
 local a,b=access[c.source_key] or {},access[c.target_key] or {}
 local cap=math.min(width*height,500000)
 local dist=new(cap,0)
 local q=new(math.min(cap,8192),0)
 q[1]=target;dist[target]=0
 local head,tail=1,1
 local delta={-width,1,width,-1}
 local dx,dy={0,1,0,-1},{-1,0,1,0}
 while head<=tail and dist[source]==nil do
  local pos=q[head];head=head+1
  local x0,y0=(pos-1)%width+left,math.floor((pos-1)/width)+top
  local nextd=dist[pos]+1
  for i=1,4 do
   local k=pos+delta[i]
   if dist[k]==nil then
    local x,y=x0+dx[i],y0+dy[i]
    if in_bounds(x,y) then
     local row=rows[y]
     local owner=row and row[x]
     local open=not owner or owner==c.source_owner or owner==c.target_owner
     if not open then
      local key=x..','..y
      open=a[key] or b[key]
     end
     if open then tail=tail+1;q[tail]=k;dist[k]=nextd else dist[k]=false end
    end
   end
  end
 end
 return dist
end
