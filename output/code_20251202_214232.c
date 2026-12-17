// V-Pilot 生成的代码
// 会话 ID: 20251202_214232
// 生成时间: 2025-12-02 21:47:15
// 需求: 帮我写一个符合 MISRA C 标准的 CAN 消息发送函数
// 状态: failed
// 迭代次数: 3

#include <stdint.h>

#define CAN_MAX_DLC 8U

/**
 * @brief 发送CAN消息
 * @param can_id CAN标识符（11位或29位）
 * @param data_length 数据长度（0-8字节）
 * @param data 指向数据缓冲区的常量指针（只读）
 * @return 返回状态：0表示成功，非0表示错误代码
 */
uint8_t can_send_message(uint32_t can_id, uint8_t data_length, const uint8_t* data)
{
    /* 参数验证 */
    if (data == NULL)
    {
        /* 空指针检查 */
        return 1U;
    }

    /* 数据长度边界验证，避免隐式类型转换 */
    if (data_length > (uint8_t)CAN_MAX_DLC)
    {
        /* 数据长度超限 */
        return 2U;
    }

    /* 调用底层驱动 */
    uint8_t driver_error = can_driver_send(can_id, data_length, data);
    if (driver_error != 0U)
    {
        /* 检查底层函数返回值 */
        return driver_error;
    }

    return 0U; /* 成功 */
}