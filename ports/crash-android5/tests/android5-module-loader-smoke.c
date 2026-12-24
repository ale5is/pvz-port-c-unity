#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <dlfcn.h>

typedef void (*pavo_recomp_function_v1)(uint8_t *rdram, void *ctx);
typedef struct pavo_game_api_v1 {
    uint32_t abi_version;
    uint32_t struct_size;
    int32_t (*init)(void);
    void (*shutdown)(void);
    void (*dispatch)(uint8_t *rdram, void *ctx, uint32_t guest_address);
    pavo_recomp_function_v1 (*lookup)(uint32_t guest_address);
} pavo_game_api_v1;
typedef const pavo_game_api_v1 *(*get_api_fn)(uint32_t);

int main(int argc, char **argv) {
    if (argc != 2) return 10;
    void *module = dlopen(argv[1], RTLD_NOW | RTLD_LOCAL);
    if (!module) {
        fprintf(stderr, "DLOPEN_FAILED: %s\n", dlerror());
        return 11;
    }
    get_api_fn get_api = (get_api_fn)dlsym(module, "pavo_game_get_api");
    if (!get_api) { fprintf(stderr, "DLSYM_FAILED: %s\n", dlerror()); dlclose(module); return 12; }
    const pavo_game_api_v1 *api = get_api(1u);
    if (!api || api->abi_version != 1u || api->struct_size < sizeof(*api) ||
        !api->init || !api->shutdown || !api->dispatch || !api->lookup) {
        fprintf(stderr, "ABI_DESCRIPTOR_INVALID\n"); dlclose(module); return 13;
    }
    if (get_api(2u) != 0 || api->init() != 0) {
        fprintf(stderr, "ABI_VERSION_OR_INIT_FAILED\n"); dlclose(module); return 14;
    }
    uint8_t ram[4] = {0,0,0,0};
    api->dispatch(ram, 0, 0x1234u);
    if (ram[0] != 0x34u) { fprintf(stderr, "DISPATCH_FAILED\n"); dlclose(module); return 15; }
    pavo_recomp_function_v1 fn = api->lookup(0x80010000u);
    if (!fn || api->lookup(0x80010004u) != 0) {
        fprintf(stderr, "LOOKUP_FAILED\n"); dlclose(module); return 16;
    }
    fn(ram, 0);
    if (ram[1] != 0x5au) { fprintf(stderr, "LOOKUP_CALL_FAILED\n"); dlclose(module); return 17; }
    api->shutdown();
    if (dlclose(module) != 0) { fprintf(stderr, "DLCLOSE_FAILED\n"); return 18; }
    puts("MODULE_DLOPEN_OK abi=1 dispatch=ok lookup=ok unload=ok");
    return 0;
}
