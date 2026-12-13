import axios from 'axios';

const api = axios.create({
    baseURL: '/api/admin',
    timeout: 5000
});

// 플레이어 목록 조회
export async function getPlayers(apiKey) {
    const response = await api.get('/players', {
        headers: {
            'X-Admin-Key': apiKey
        }
    });

    return response.data;
}

// 플레이어 밴 해제
export async function unbanPlayer(apiKey, sessionId) {
    const response = await api.post(
        `/players/${encodeURIComponent(sessionId)}/unban`,
        null,
        {
            headers: {
                'X-Admin-Key': apiKey
            }
        }
    );

    return response.data;
}

// 보안 이벤트 조회
export async function getEvents(apiKey, limit = 100) {
    const response = await api.get('/events', {
        headers: {
            'X-Admin-Key': apiKey
        },
        params: {
            limit
        }
    });

    return response.data;
}

// 보안 통계 조회
export async function getStats(apiKey) {
    const response = await api.get('/stats', {
        headers: {
            'X-Admin-Key': apiKey
        }
    });

    return response.data;
}