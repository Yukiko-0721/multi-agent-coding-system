// V-Pilot 生成的代码
// 会话 ID: 20260513_052148_349897
// 生成时间: 2026-05-13 05:21:48
// 需求: 帮我写一个 CAN 消息发送函数
// 状态: finished
// 迭代次数: 1

#include <stdint.h>
#include <stdbool.h>

#define CAN_MAX_DATA_LENGTH ((uint8_t)8U)

typedef struct
{
    uint32_t id;
    uint8_t data[CAN_MAX_DATA_LENGTH];
    uint8_t length;
} can_message_t;

bool can_prepare_message(can_message_t * const message,
                         const uint32_t id,
                         const uint8_t * const data,
                         const uint8_t length)
{
    uint8_t index;

    if ((message == 0) || (data == 0) || (length > CAN_MAX_DATA_LENGTH)) {
        return false;
    }

    message->id = id;
    message->length = length;

    for (index = 0U; index < length; index++) {
        message->data[index] = data[index];
    }

    return true;
}