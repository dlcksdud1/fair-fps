import { useState, useEffect } from 'react';
import { Activity, Search } from 'lucide-react';
import { getEvents } from '../api/adminApi';

const SECURITY_TYPES = [
    'cheat_detected',
    'player_banned',
    'player_unbanned',
    'reconnect_blocked',
    'pickup_rejected',
    'session_rejected',
    'join_rejected'
];

function getEventColor(type) {
    switch (type) {
        case 'player_banned':
        case 'reconnect_blocked':
            return 'danger';

        case 'cheat_detected':
        case 'pickup_rejected':
        case 'session_rejected':
        case 'join_rejected':
            return 'warning';

        case 'player_unbanned':
            return 'success';

        default:
            return 'info';
    }
}

function formatTime(value) {
    if (!value) return '-';

    // SQLite CURRENT_TIMESTAMP는 UTC 기준
    const date = new Date(
        value.replace(' ', 'T') + 'Z'
    );

    return Number.isNaN(date.getTime())
        ? value
        : date.toLocaleString('ko-KR');
}

export default function SecurityLogs({
    apiKey,
    onLogout
}) {
    const [events, setEvents] = useState([]);
    const [search, setSearch] = useState('');
    const [filter, setFilter] = useState('security');
    const [error, setError] = useState('');

    useEffect(() => {
        let active = true;
        let timer;

        async function refreshEvents() {
            try {
                const data = await getEvents(apiKey);

                if (active) {
                    setEvents(data);
                    setError('');
                }

            } catch (err) {
                if (!active) return;

                if (err.response?.status === 401) {
                    onLogout();
                    return;
                }

                setError('보안 로그 조회에 실패했습니다.');

            } finally {
                if (active) {
                    timer = setTimeout(
                        refreshEvents,
                        2000
                    );
                }
            }
        }

        refreshEvents();

        return () => {
            active = false;
            clearTimeout(timer);
        };

    }, [apiKey, onLogout]);

    const keyword = search.trim().toLowerCase();

    const filteredEvents = events.filter((event) => {
        const matchesFilter =
            filter === 'all' ||
            (
                filter === 'security' &&
                SECURITY_TYPES.includes(event.event_type)
            ) ||
            event.event_type === filter;

        const matchesSearch = [
            event.display_name,
            event.player_id,
            event.event_type,
            event.detail,
            event.ip_address
        ].some((value) =>
            String(value ?? '')
                .toLowerCase()
                .includes(keyword)
        );

        return matchesFilter && matchesSearch;
    });

    return (
        <section className="panel security-panel">

            <div className="panel-header">
                <h2 className="security-title">
                    <Activity size={22} />
                    Security Events
                </h2>

                <span className="muted">
                    {filteredEvents.length}건 표시
                </span>
            </div>

            <div className="log-toolbar">

                <div className="search-box">
                    <Search size={18} />

                    <input
                        value={search}
                        onChange={(e) =>
                            setSearch(e.target.value)
                        }
                        placeholder="닉네임, 이벤트, 내용 검색"
                    />
                </div>

                <select
                    className="log-filter"
                    value={filter}
                    onChange={(e) =>
                        setFilter(e.target.value)
                    }
                >
                    <option value="all">
                        전체 이벤트
                    </option>

                    <option value="security">
                        보안 이벤트
                    </option>

                    <option value="cheat_detected">
                        치트 탐지
                    </option>

                    <option value="player_banned">
                        밴 기록
                    </option>

                    <option value="player_unbanned">
                        밴 해제 기록
                    </option>

                    <option value="reconnect_blocked">
                        재접속 차단
                    </option>
                </select>

            </div>

            {error && (
                <div className="dashboard-error">
                    {error}
                </div>
            )}

            <div className="table-wrapper log-table-wrapper">

                <table className="player-table log-table">

                    <thead>
                        <tr>
                            <th>ID</th>
                            <th>발생 시간</th>
                            <th>플레이어</th>
                            <th>이벤트</th>
                            <th>상세 내용</th>
                            <th>IP 주소</th>
                        </tr>
                    </thead>

                    <tbody>
                        {filteredEvents.map((event) => (
                            <tr key={event.id}>

                                <td className="muted">
                                    #{event.id}
                                </td>

                                <td>
                                    {formatTime(event.occurred_at)}
                                </td>

                                <td>
                                    {event.display_name ||
                                     event.player_id?.slice(0, 8) ||
                                     '-'}
                                </td>

                                <td>
                                    <span className={
                                        `event-badge ${
                                            getEventColor(
                                                event.event_type
                                            )
                                        }`
                                    }>
                                        {event.event_type}
                                    </span>
                                </td>

                                <td className="event-detail">
                                    {event.detail}
                                </td>

                                <td>
                                    {event.ip_address || '-'}
                                </td>

                            </tr>
                        ))}

                        {filteredEvents.length === 0 && (
                            <tr>
                                <td
                                    colSpan={6}
                                    className="empty-table"
                                >
                                    표시할 이벤트가 없습니다.
                                </td>
                            </tr>
                        )}
                    </tbody>

                </table>
            </div>

            <p className="log-caption">
                최근 100개 이벤트 기준 · 자동 갱신
            </p>

        </section>
    );
}