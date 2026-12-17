// V-Pilot 生成的代码
// 会话 ID: 20251202_213809
// 生成时间: 2025-12-02 21:40:19
// 需求: 帮我写一个符合 MISRA C 标准的 CAN 消息发送函数
// 状态: failed
// 迭代次数: 3

#define CAN_MAX_DATA_LENGTH 8U

#define CAN_SUCCESS 0U
#define CAN_ERROR_NULL_POINTER 1U
#define CAN_ERROR_DATA_LENGTH 2U
#define CAN_ERROR_SEND_FAILED 3U

uint8_t CAN_SendMessage(const CAN_Message_t* pMessage) {
    /* 检查输入指针是否为空 */
    if (NULL == pMessage) {
        return CAN_ERROR_NULL_POINTER;
    }

    /* 验证数据长度是否在有效范围内，使用符号化常量 */
    if (pMessage->data_length > CAN_MAX_DATA_LENGTH) {
        return CAN_ERROR_DATA_LENGTH;
    }

    /* 调用底层CAN硬件发送函数并检查返回状态 */
    uint8_t sendResult = CAN_Hardware_SendMessage(pMessage);
    if (CAN_SUCCESS != sendResult) {
        return CAN_ERROR_SEND_FAILED;
    }

    return CAN_SUCCESS;
}