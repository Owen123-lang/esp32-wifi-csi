/* Synthetic byte transport for Espressif esp-emu. No Wi-Fi driver is involved. */
#include <stdlib.h>
#include "driver/uart.h"
#include "freertos/FreeRTOS.h"
#include "emulated_link.h"

#define SIM_UART UART_NUM_1

void emulated_link_init(void)
{
    const uart_config_t config = {
        .baud_rate = 921600,
        .data_bits = UART_DATA_8_BITS,
        .parity = UART_PARITY_DISABLE,
        .stop_bits = UART_STOP_BITS_1,
        .flow_ctrl = UART_HW_FLOWCTRL_DISABLE,
        .source_clk = UART_SCLK_DEFAULT,
    };
    ESP_ERROR_CHECK(uart_param_config(SIM_UART, &config));
    ESP_ERROR_CHECK(uart_driver_install(SIM_UART, 2048, 0, 0, NULL, 0));
}

void emulated_link_read(void *buffer, size_t length)
{
    uint8_t *next = buffer;
    while (length) {
        int count = uart_read_bytes(SIM_UART, next, length, portMAX_DELAY);
        if (count < 0) abort();
        next += count;
        length -= count;
    }
}

esp_err_t emulated_link_write(const void *buffer, size_t length)
{
    int written = uart_write_bytes(SIM_UART, buffer, length);
    return written == (int)length ? ESP_OK : ESP_FAIL;
}

void emulated_link_iq(int8_t *values, size_t length, uint32_t sequence, uint8_t receiver)
{
    for (size_t index = 0; index < length; index += 2) {
        values[index] = (int8_t)(sequence % 7);
        values[index + 1] = (int8_t)(30 + receiver + (sequence + index / 2) % 11);
    }
}
