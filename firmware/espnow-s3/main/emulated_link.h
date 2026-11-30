#pragma once

#include <stddef.h>
#include <stdint.h>
#include "esp_err.h"

void emulated_link_init(void);
void emulated_link_read(void *buffer, size_t length);
esp_err_t emulated_link_write(const void *buffer, size_t length);
void emulated_link_iq(int8_t *values, size_t length, uint32_t sequence, uint8_t receiver);
