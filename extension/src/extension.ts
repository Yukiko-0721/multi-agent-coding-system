/**
 * V-Pilot VS Code 插件入口
 * Sprint 0: 实现基础的后端通信功能
 */
import * as vscode from 'vscode';
import axios from 'axios';

let autoSuggestEnabled = true;
let debounceTimer: NodeJS.Timeout | undefined;

/**
 * 插件激活时调用
 */
export function activate(context: vscode.ExtensionContext) {
    console.log('🚀 V-Pilot 插件已激活');

    // 读取配置
    const config = vscode.workspace.getConfiguration('v-pilot');
    autoSuggestEnabled = config.get('autoSuggest', true);
    const serverUrl = config.get('serverUrl', 'http://localhost:8000');

    // 注册命令：手动获取建议
    const getSuggestionCmd = vscode.commands.registerCommand(
        'v-pilot.getSuggestion',
        async () => {
            const editor = vscode.window.activeTextEditor;
            if (!editor) {
                vscode.window.showWarningMessage('请打开一个代码文件');
                return;
            }

            const code = editor.document.getText();
            await fetchGeneration(code, serverUrl, editor);
        }
    );

    // 注册命令：切换自动建议
    const toggleAutoSuggestCmd = vscode.commands.registerCommand(
        'v-pilot.toggleAutoSuggest',
        () => {
            autoSuggestEnabled = !autoSuggestEnabled;
            vscode.window.showInformationMessage(
                `V-Pilot 自动建议已${autoSuggestEnabled ? '开启' : '关闭'}`
            );
        }
    );

    // 监听文档变化（自动建议）
    const changeListener = vscode.workspace.onDidChangeTextDocument(
        (event) => {
            if (!autoSuggestEnabled) return;

            const editor = vscode.window.activeTextEditor;
            if (!editor || event.document !== editor.document) return;

            // 防抖：用户停止输入 500ms 后才发送请求
            if (debounceTimer) {
                clearTimeout(debounceTimer);
            }

            const debounceMs = config.get('debounceMs', 500);
            debounceTimer = setTimeout(async () => {
                const code = editor.document.getText();
                console.log('📝 代码变化，准备获取建议...');
                await fetchSuggestion(code, serverUrl, editor);
            }, debounceMs);
        }
    );

    context.subscriptions.push(getSuggestionCmd, toggleAutoSuggestCmd, changeListener);
}

/**
 * 从后端获取代码建议
 */
async function fetchSuggestion(
    code: string,
    serverUrl: string,
    editor: vscode.TextEditor
): Promise<void> {
    try {
        console.log(`🌐 发送请求到: ${serverUrl}/api/suggest`);

        const response = await axios.post(
            `${serverUrl}/api/suggest`,
            {
                code: code,
                language: editor.document.languageId,
                context: ''
            },
            {
                timeout: 10000,
                headers: {
                    'Content-Type': 'application/json'
                }
            }
        );

        const { suggestion, status } = response.data;

        if (status === 'success') {
            console.log('✅ 收到建议:', suggestion);
            
            // 在输出面板显示建议（Sprint 0 简单实现）
            const outputChannel = vscode.window.createOutputChannel('V-Pilot');
            outputChannel.clear();
            outputChannel.appendLine('=== V-Pilot 代码建议 ===');
            outputChannel.appendLine(suggestion);
            outputChannel.show(true);
        }
    } catch (error: any) {
        if (error.code === 'ECONNREFUSED') {
            console.error('❌ 无法连接到后端服务，请确保后端已启动');
            vscode.window.showErrorMessage(
                'V-Pilot: 无法连接到后端服务 (http://localhost:8000)'
            );
        } else {
            console.error('❌ 请求失败:', error.message);
            vscode.window.showErrorMessage(`V-Pilot 错误: ${error.message}`);
        }
    }
}

/**
 * 从后端运行完整的多智能体生成流程。
 */
async function fetchGeneration(
    code: string,
    serverUrl: string,
    editor: vscode.TextEditor
): Promise<void> {
    try {
        console.log(`🌐 发送请求到: ${serverUrl}/api/generate`);

        const response = await axios.post(
            `${serverUrl}/api/generate`,
            {
                code: code,
                language: editor.document.languageId,
                context: ''
            },
            {
                timeout: 120000,
                headers: {
                    'Content-Type': 'application/json'
                }
            }
        );

        const { code: generatedCode, status, iterations, reviews } = response.data;
        const outputChannel = vscode.window.createOutputChannel('V-Pilot');
        outputChannel.clear();
        outputChannel.appendLine('=== V-Pilot 多智能体生成 ===');
        outputChannel.appendLine(`状态: ${status}`);
        outputChannel.appendLine(`迭代次数: ${iterations}`);
        outputChannel.appendLine('');
        outputChannel.appendLine(generatedCode || '');

        if (Array.isArray(reviews) && reviews.length > 0) {
            outputChannel.appendLine('');
            outputChannel.appendLine('=== 审查意见 ===');
            for (const review of reviews) {
                outputChannel.appendLine(
                    `[${review.severity}] ${review.message}`
                );
            }
        }

        outputChannel.show(true);
    } catch (error: any) {
        if (error.code === 'ECONNREFUSED') {
            console.error('❌ 无法连接到后端服务，请确保后端已启动');
            vscode.window.showErrorMessage(
                'V-Pilot: 无法连接到后端服务 (http://localhost:8000)'
            );
        } else {
            console.error('❌ 生成请求失败:', error.message);
            vscode.window.showErrorMessage(`V-Pilot 错误: ${error.message}`);
        }
    }
}

/**
 * 插件停用时调用
 */
export function deactivate() {
    console.log('👋 V-Pilot 插件已停用');
    if (debounceTimer) {
        clearTimeout(debounceTimer);
    }
}
