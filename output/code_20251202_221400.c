// V-Pilot 生成的代码
// 会话 ID: 20251202_221400
// 生成时间: 2025-12-02 22:15:05
// 需求: 帮我写一个符合 MISRA C 标准的 CAN 消息发送函数
// 状态: finished
// 迭代次数: 1

#include <stdint.h>

#define CAN_SEND_SUCCESS ((uint8_t)0U)
#define CAN_SEND_ERROR_INVALID_POINTER ((uint8_t)1U)
#define CAN_SEND_ERROR_INVALID_LENGTH ((uint8_t)2U)
#define CAN_SEND_ERROR_TRANSMIT_FAILED ((uint8_t)3U)
#define MAX_CAN_DATA_LENGTH ((uint8_t)8U)

static uint8_t can_transmit_hardware(uint32_t can_id, uint8_t data_length, const uint8_t *data_ptr) {
    /* This function simulates hardware transmission. In real implementation, 
       it would access CAN controller registers directly. It returns a status 
       indicating success or failure. */
    (void)can_id;
    (void)data_length;
    (void)data_ptr;
    return CAN_SEND_SUCCESS;
}

uint8_t can_send_message(uint32_t can_id, uint8_t data_length, const uint8_t *data_ptr) {
    /* Validates input parameters before sending CAN message */
    
    /* Check for null pointer */
    if (data_ptr == NULL) {
        return CAN_SEND_ERROR_INVALID_POINTER;
    }
    
    /* Check data length against maximum allowed (0-8 bytes) */
    if (data_length > MAX_CAN_DATA_LENGTH) {
        return CAN_SEND_ERROR_INVALID_LENGTH;
    }
    
    /* Local buffer for hardware transmission */
    uint8_t hardware_buffer[8U];
    
    /* Copy data to hardware buffer using explicit loop (no memcpy) */
    for (uint8_t i = 0U; i < data_length; i++) {
        hardware_buffer[i] = data_ptr[i];
    }
    
    /* Transmit message via hardware interface */
    uint8_t transmit_status = can_transmit_hardware(can_id, data_length, hardware_buffer);
    if (transmit_status != CAN_SEND_SUCCESS) {
        return CAN_SEND_ERROR_TRANSMIT_FAILED;
    }
    
    return CAN_SEND_SUCCESS;
}