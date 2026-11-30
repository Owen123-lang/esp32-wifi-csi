idf_component_register(SRCS "app_main.c" INCLUDE_DIRS "."
    REQUIRES esp_wifi esp_event esp_netif esp_timer esp_system nvs_flash PRIV_REQUIRES esp_driver_uart)

if(CONFIG_CSI_EMULATED_LINK)
    target_sources(${COMPONENT_LIB} PRIVATE "emulated_link.c")
endif()
