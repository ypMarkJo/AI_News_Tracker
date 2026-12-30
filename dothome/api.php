<?php
declare(strict_types=1);
require_once __DIR__ . '/common.php';
$config = require __DIR__ . '/config.php';
$request = input('HTTP_X_NEWS_KEY', $config['api_key']);
$initial = null;
$action = $request['action'] ?? '';

if ($action === 'migrate') {
    $bot = telegram($config['bot_token'], 'getMe', []);
    if ((string)($bot['id'] ?? '') !== $request['bot_id'] ||
        $config['admin_id'] !== $request['admin_id'] ||
        !preg_match('/^[1-9][0-9]{0,15}$/D', $config['admin_id'])) {
        http_response_code(409);
        exit;
    }
    $initial = array_fill_keys($request['ids'], 0);
} elseif (!in_array($action, ['remove', 'list'], true)) {
    http_response_code(400);
    exit;
}

$ids = withSubscribers($config, function (array &$members) use ($action, $request): array {
    if ($action === 'remove') {
        unset($members[$request['id']]);
    }
    return subscriberIds($members);
}, $initial);
header('Content-Type: application/json');
header('Cache-Control: no-store');
echo json_encode(['ids' => $ids], JSON_THROW_ON_ERROR);
