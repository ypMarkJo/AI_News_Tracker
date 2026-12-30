<?php
declare(strict_types=1);

ini_set('display_errors', '0');
set_exception_handler(function (Throwable $error): void {
    http_response_code(500);
    echo 'Server error';
});

function input(string $header, string $expected): array
{
    if ($_SERVER['REQUEST_METHOD'] !== 'POST' || strlen($expected) < 32 ||
        !hash_equals($expected, $_SERVER[$header] ?? '')) {
        http_response_code(403);
        exit;
    }
    return json_decode(file_get_contents('php://input'), true, 512, JSON_THROW_ON_ERROR);
}

function withSubscribers(array $config, callable $handle, ?array $initial = null)
{
    $root = realpath($_SERVER['DOCUMENT_ROOT']);
    $path = $config['storage_dir'];
    umask(0077);
    if (!is_dir($path) && !mkdir($path, 0700) && !is_dir($path)) {
        throw new RuntimeException('Cannot create storage');
    }
    $dir = realpath($path);
    if (!$root || !$dir || str_starts_with($dir . '/', $root . '/') || !is_writable($dir)) {
        throw new RuntimeException('Private storage required');
    }
    $file = $dir . '/subscribers.enc';
    // 교체되는 데이터 파일이 아니라 고정된 별도 파일을 잠근다.
    $lock = fopen($dir . '/subscribers.lock', 'c');
    if (!$lock || !flock($lock, LOCK_EX)) {
        throw new RuntimeException('Lock failed');
    }
    try {
        $key = hash_hmac('sha256', 'subscriber-storage', $config['api_key'], true);
        $before = null;
        if (is_file($file)) {
            $raw = file_get_contents($file);
            $n = SODIUM_CRYPTO_SECRETBOX_NONCEBYTES;
            $json = sodium_crypto_secretbox_open(substr($raw, $n), substr($raw, 0, $n), $key);
            if ($json === false) {
                throw new RuntimeException('Cannot decrypt subscribers');
            }
            $before = json_decode($json, true, 512, JSON_THROW_ON_ERROR);
        } elseif ($initial === null) {
            throw new RuntimeException('Migration required');
        }
        $members = $before ?? $initial;
        $result = $handle($members);
        if ($members !== $before) {
            $nonce = random_bytes(SODIUM_CRYPTO_SECRETBOX_NONCEBYTES);
            $payload = $nonce . sodium_crypto_secretbox(json_encode($members, JSON_THROW_ON_ERROR), $nonce, $key);
            $temp = tempnam($dir, 'news-');
            if (!$temp || file_put_contents($temp, $payload) !== strlen($payload) || !rename($temp, $file)) {
                throw new RuntimeException('Cannot save subscribers');
            }
        }
        return $result;
    } finally {
        if (!empty($temp) && is_file($temp)) {
            unlink($temp);
        }
        fclose($lock);
    }
}

function telegram(string $token, string $method, array $params): array
{
    $curl = curl_init("https://api.telegram.org/bot{$token}/{$method}");
    curl_setopt_array($curl, [
        CURLOPT_POST => true,
        CURLOPT_HTTPHEADER => ['Content-Type: application/json'],
        CURLOPT_POSTFIELDS => json_encode($params, JSON_THROW_ON_ERROR),
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_CONNECTTIMEOUT => 4,
        CURLOPT_TIMEOUT => 10,
    ]);
    $response = json_decode(curl_exec($curl) ?: '{}', true);
    if (empty($response['ok']) && ($response['error_code'] ?? 0) !== 403) {
        throw new RuntimeException('Telegram request failed');
    }
    return $response['result'] ?? [];
}

function subscriberIds(array $members): array
{
    return array_map('strval', array_keys($members));
}
