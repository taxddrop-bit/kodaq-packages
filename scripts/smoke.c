#include <png.h>
#include <zlib.h>
#include <zstd.h>
#include <lz4.h>
#include <lua.h>
#include <lauxlib.h>
#include <stdio.h>
int main(void){
 lua_State *vm=luaL_newstate();
 if(!vm)return 1;
 printf("lua %.0f, PNG %lu, zlib %s, LZ4 %s, Zstd %s\n",lua_version(vm),(unsigned long)png_access_version_number(),zlibVersion(),LZ4_versionString(),ZSTD_versionString());
 lua_close(vm);
 return 0;
}
