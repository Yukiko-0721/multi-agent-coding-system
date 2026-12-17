// V-Pilot 生成的代码
// 会话 ID: 20251202_221514
// 生成时间: 2025-12-02 22:18:53
// 需求: 帮我写一个符合 MISRA C 标准的 CAN 消息发送函数
// 状态: finished
// 迭代次数: 2

#include <stdint.h>

#define CAN_STANDARD_ID_MIN ((uint32_t)0U)
#define CAN_STANDARD_ID_MAX ((uint32_t)0x7FFU)
#define CAN_MAX_DLC ((uint8_t)8U)

typedef enum {
    CAN_ERROR_NONE = 0U,
    CAN_ERROR_INVALID_ID,
    CAN_ERROR_INVALID_DLC,
    CAN_ERROR_NULL_POINTER,
    CAN_ERROR_SEND_FAILED
} Can_ErrorCode;

Can_ErrorCode Can_SendMessage(uint32_t id, uint8_t dlc, const uint8_t* data)
{
    /* 检查 CAN ID 是否在有效范围内 */
    if (id < CAN_STANDARD_ID_MIN || id > CAN_STANDARD_ID_MAX)
    {
        return CAN_ERROR_INVALID_ID;
    }

    /* 检查 DLC 是否在有效范围内 (0-8) */
    if (dlc > CAN_MAX_DLC)
    {
        return CAN_ERROR_INVALID_DLC;
    }

    /* 检查数据指针是否为空 */
    if (data == NULL)
    {
        return CAN_ERROR_NULL_POINTER;
    }

    /* 内部缓冲区用于 CAN 传输，大小根据 DLC 动态适应 */
    uint8_t canBuffer[8U];

    /* 用显式循环复制数据到内部缓冲区，避免使用 memcpy */
    for (uint8_t i = 0U; i < dlc; i++)
    {
        canBuffer[i] = data[i];
    }

    /* 调用底层 CAN 驱动进行发送 */
    if (Can_Driver_Send(id, dlc, canBuffer) != 0)
    {
        return CAN_ERROR_SEND_FAILED;
    }

    return CAN_ERROR_NONE;
}