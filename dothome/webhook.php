<?php
declare(strict_types=1);
require_once __DIR__ . '/common.php';
$config = require __DIR__ . '/config.php';
if (strlen($config['api_key']) < 32) {
    http_response_code(503);
    exit;
}
$update = input('HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN',
    hash_hmac('sha256', 'telegram-webhook', $config['api_key']));
if (isset($update['check'])) {
    echo hash_hmac('sha256', $update['check'], $config['api_key']);
    exit;
}
$msg = $update['message'] ?? [];
$id = (string)($msg['chat']['id'] ?? '');
if (($msg['chat']['type'] ?? '') !== 'private' || $id === '' ||
    (string)($msg['from']['id'] ?? '') !== $id) {
    exit;
}
$parts = preg_split('/\s+/', trim($msg['text'] ?? ''));
$command = strtolower(explode('@', $parts[0])[0]);
$admin = $id === $config['admin_id'];
$params = withSubscribers($config, function (array &$members) use ($command, $parts, $id, $admin): array {
    $params = ['chat_id' => $id];
    if (in_array($command, ['/start', '/subscribe'], true)) {
        $members[$id] ??= time();
        $reply = "구독 완료! 매일 아침 8시 AI 뉴스를 보내드려요.\n해지: /stop";
    } elseif (in_array($command, ['/stop', '/unsubscribe'], true)) {
        unset($members[$id]);
        $reply = $admin ? '일반 구독을 해지했어요. 관리자 발송은 유지됩니다.' : '구독을 해지했어요. 재구독: /start';
    } elseif (!in_array($command, ['/admin', '/stats', '/list', '/remove'], true)) {
        return [];
    } elseif (!$admin) {
        $reply = '관리자만 사용할 수 있는 명령어예요.';
    } elseif ($command === '/list') {
        // 구독 파일 잠금을 해제한 뒤 Telegram에 프로필을 요청한다.
        return ['members' => $members];
    } elseif ($command === '/remove') {
        $target = $parts[1] ?? '';
        if (!preg_match('/^[1-9][0-9]{0,15}$/D', $target)) {
            $reply = '사용법: /remove ChatID';
        } elseif (($parts[2] ?? '') !== '확인') {
            $reply = "해지하려면 입력하세요: /remove {$target} 확인";
        } else {
            $reply = isset($members[$target]) ? '구독 해지 완료' : '등록되지 않은 구독자입니다.';
            unset($members[$target]);
        }
    } else {
        $ids = subscriberIds($members);
        $count = count($ids);
        $total = $count + (int)!in_array($id, $ids, true);
        $midnight = (new DateTimeImmutable('today', new DateTimeZone('Asia/Seoul')))->getTimestamp();
        $today = count(array_filter($members, fn($joined) => $joined >= $midnight));
        $reply = "⚙️ AI 뉴스 알리미 관리자\n구독자: {$count}명\n오늘 가입: {$today}명\n발송 대상(관리자 포함): {$total}명";
        $params['reply_markup'] = ['keyboard' => [['/stats', '/list'], ['/remove']], 'resize_keyboard' => true];
    }
    $params['text'] = $reply;
    return $params;
});
if (isset($params['members'])) {
    $params = [
        'chat_id' => $id,
        'text' => subscriberList($config['bot_token'], $params['members'], (int)($parts[1] ?? 1)),
        'protect_content' => true,
    ];
}
if ($params) {
    telegram($config['bot_token'], 'sendMessage', $params);
}

function subscriberList(string $token, array $members, int $page): string
{
    $size = 5;
    $count = count($members);
    $seoul = new DateTimeZone('Asia/Seoul');
    $pages = max(1, (int)ceil($count / $size));
    $page = max(1, min($page, $pages));
    $offset = ($page - 1) * $size;
    $lines = ["👥 구독자 {$count}명 ({$page}/{$pages}쪽)"];
    $deadline = microtime(true) + 5;
    foreach (array_slice(subscriberIds($members), $offset, $size) as $i => $chatId) {
        $profile = [];
        if (microtime(true) < $deadline) {
            try {
                $profile = telegram($token, 'getChat', ['chat_id' => $chatId]);
            } catch (RuntimeException $e) {
                // 한 명의 프로필을 조회하지 못해도 나머지 목록은 표시한다.
            }
        }
        $name = trim(($profile['first_name'] ?? '') . ' ' . ($profile['last_name'] ?? ''));
        $name = preg_replace('/[\s\p{Cc}\x{202A}-\x{202E}\x{2066}-\x{2069}]+/u', ' ', $name);
        $username = !empty($profile['username']) ? '@' . $profile['username'] : '';
        $label = $name !== '' && $username !== '' ? "{$name} ({$username})" : $name . $username;
        $number = $offset + $i + 1;
        $joined = $members[$chatId];
        $date = $joined > 0
            ? (new DateTimeImmutable("@{$joined}"))->setTimezone($seoul)->format('Y-m-d')
            : '기록 없음';
        $lines[] = "{$number}. " . ($label !== '' ? "{$label}\n   " : '') . "ID: {$chatId}\n   가입일: {$date}";
    }
    if ($page < $pages) {
        $lines[] = '다음: /list ' . ($page + 1);
    }
    return implode("\n\n", $lines);
}
