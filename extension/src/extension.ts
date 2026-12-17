import * as vscode from 'vscode';
import axios from 'axios';

let autoSuggestEnabled = true;
let debounceTimer: NodeJS.Timeout | undefined;

export function activate(context: vscode.ExtensionContext) {
    console.log('V-Pilot 插件已激活。');

    const config = vscode.workspace.getConfiguration('v-pilot');
    autoSuggestEnabled = config.get('autoSuggest', true);
    const serverUrl = config.get('serverUrl', 'http://localhost:8000');

    const getSuggestionCmd = vscode.commands.registerCommand(
        'v-pilot.getSuggestion',
        async () => {
            const editor = vscode.window.activeTextEditor;
            if (!editor) {
                vscode.window.showWarningMessage('请先打开一个代码文件。');
                return;
            }

            const code = editor.document.getText();
            await fetchGeneration(code, serverUrl, editor);
        }
    );

    const toggleAutoSuggestCmd = vscode.commands.registerCommand(
        'v-pilot.toggleAutoSuggest',
        () => {
            autoSuggestEnabled = !autoSuggestEnabled;
            const status = autoSuggestEnabled ? '已开启' : '已关闭';
            vscode.window.showInformationMessage(`V-Pilot 自动建议${status}。`);
        }
    );

    const changeListener = vscode.workspace.onDidChangeTextDocument(
        (event) => {
            if (!autoSuggestEnabled) {
                return;
            }

            const editor = vscode.window.activeTextEditor;
            if (!editor || event.document !== editor.document) {
                return;
            }

            if (debounceTimer) {
                clearTimeout(debounceTimer);
            }

            const debounceMs = config.get('debounceMs', 500);
            debounceTimer = setTimeout(async () => {
                const code = editor.document.getText();
                await fetchSuggestion(code, serverUrl, editor);
            }, debounceMs);
        }
    );

    context.subscriptions.push(getSuggestionCmd, toggleAutoSuggestCmd, changeListener);
}

async function fetchSuggestion(
    code: string,
    serverUrl: string,
    editor: vscode.TextEditor
): Promise<void> {
    try {
        const response = await axios.post(
            `${serverUrl}/api/suggest`,
            {
                code,
                language: editor.document.languageId,
                context: ''
            },
            {
                timeout: 10000,
                headers: { 'Content-Type': 'application/json' }
            }
        );

        const { suggestion, status } = response.data;
        if (status === 'success') {
            const outputChannel = vscode.window.createOutputChannel('V-Pilot');
            outputChannel.clear();
            outputChannel.appendLine('=== V-Pilot 代码建议 ===');
            outputChannel.appendLine(suggestion);
            outputChannel.show(true);
        }
    } catch (error: any) {
        showRequestError(error);
    }
}

async function fetchGeneration(
    code: string,
    serverUrl: string,
    editor: vscode.TextEditor
): Promise<void> {
    try {
        const response = await axios.post(
            `${serverUrl}/api/generate`,
            {
                code,
                language: editor.document.languageId,
                context: ''
            },
            {
                timeout: 120000,
                headers: { 'Content-Type': 'application/json' }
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
                outputChannel.appendLine(`[${review.severity}] ${review.message}`);
            }
        }

        outputChannel.show(true);
    } catch (error: any) {
        showRequestError(error);
    }
}

function showRequestError(error: any): void {
    if (error.code === 'ECONNREFUSED') {
        vscode.window.showErrorMessage(
            'V-Pilot 无法连接到后端服务：http://localhost:8000。'
        );
        return;
    }

    vscode.window.showErrorMessage(`V-Pilot 错误：${error.message}`);
}

export function deactivate() {
    console.log('V-Pilot 插件已停用。');
    if (debounceTimer) {
        clearTimeout(debounceTimer);
    }
}
