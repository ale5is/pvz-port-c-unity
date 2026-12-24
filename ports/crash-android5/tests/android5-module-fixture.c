#include <stdint.h>
#include <stddef.h>

typedef void (*pavo_recomp_function_v1)(uint8_t *rdram, void *ctx);

typedef struct pavo_game_api_v1 {
    uint32_t abi_version;
    uint32_t struct_size;
    int32_t (*init)(void);
    void (*shutdown)(void);
    void (*dispatch)(uint8_t *rdram, void *ctx, uint32_t guest_address);
    pavo_recomp_function_v1 (*lookup)(uint32_t guest_address);
} pavo_game_api_v1;

static int32_t fixture_init(void) { return 0; }
static void fixture_shutdown(void) {}
static void fixture_dispatch(uint8_t *rdram, void *ctx, uint32_t address) {
    (void)ctx;
    if (rdram) rdram[0] = (uint8_t)(address & 0xffu);
}
static void fixture_function(uint8_t *rdram, void *ctx) {
    (void)ctx;
    if (rdram) rdram[1] = 0x5au;
}
static pavo_recomp_function_v1 fixture_lookup(uint32_t address) {
    return address == 0x80010000u ? fixture_function : (pavo_recomp_function_v1)0;
}
static const pavo_game_api_v1 fixture_api = {
    1u, (uint32_t)sizeof(pavo_game_api_v1),
    fixture_init, fixture_shutdown, fixture_dispatch, fixture_lookup
};

__attribute__((visibility("default")))
const pavo_game_api_v1 *pavo_game_get_api(uint32_t requested_abi) {
    return requested_abi == 1u ? &fixture_api : (const pavo_game_api_v1 *)0;
}
