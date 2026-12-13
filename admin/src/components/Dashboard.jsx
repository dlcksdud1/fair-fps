import { useState, useEffect, useRef, useCallback } from 'react';

import {
    ShieldCheck,
    Users,
    UserCheck,
    Ban,
    LogOut,
    RefreshCw
} from 'lucide-react';

import {
    getPlayers,
    unbanPlayer
} from '../api/adminApi';

import StatCard from './StatCard';
import PlayerTable from './PlayerTable';
import SecurityLogs from './SecurityLogs';
import SecurityCharts from './SecurityCharts';

import '../Dashboard.css';

export default function Dashboard({
    apiKey,
    initialPlayers,
    onLogout
}) {
    const [players, setPlayers] = useState(initialPlayers);
    const [error, setError] = useState('');
    const [notice, setNotice] = useState('');
    const [pendingId, setPendingId] = useState(null);
    const [lastUpdated, setLastUpdated] = useState(null);

    const refreshing = useRef(false);
    const unbanning = useRef(false);

    // 플레이어 목록 갱신
    const refreshPlayers = useCallback(async () => {
        if (refreshing.current || unbanning.current) {
            return;
        }

        refreshing.current = true;

        try {
            const data = await getPlayers(apiKey);

            if (!unbanning.current) {
                setPlayers(data);
                setLastUpdated(new Date());
                setError('');
            }

        } catch (err) {
            if (err.response?.status === 401) {
                onLogout();
                return;
            }

            setError('플레이어 정보를 불러오지 못했습니다.');

        } finally {
            refreshing.current = false;
        }
    }, [apiKey, onLogout]);

    // 2초마다 자동 갱신
    useEffect(() => {
        refreshPlayers();

        const timer = setInterval(
            refreshPlayers,
            2000
        );

        return () => clearInterval(timer);
    }, [refreshPlayers]);

    // 밴 해제
    async function handleUnban(player) {
        if (unbanning.current) {
            return;
        }

        const confirmed = window.confirm(
            `${player.display_name}의 밴을 해제하시겠습니까?`
        );

        if (!confirmed) {
            return;
        }

        unbanning.current = true;
        setPendingId(player.session_id);
        setError('');
        setNotice('');

        try {
            await unbanPlayer(
                apiKey,
                player.session_id
            );

            setPlayers((previous) =>
                previous.map((p) =>
                    p.session_id === player.session_id
                        ? {
                            ...p,
                            banned_at: null,
                            ban_reason: null
                        }
                        : p
                )
            );

            setNotice(
                `${player.display_name}의 밴이 해제되었습니다.`
            );

        } catch (err) {
            if (err.response?.status === 401) {
                onLogout();
                return;
            }

            setError(
                err.response?.data?.detail ||
                '밴 해제에 실패했습니다.'
            );

        } finally {
            unbanning.current = false;
            setPendingId(null);
        }

        await refreshPlayers();
    }

    // 통계 계산
    const totalPlayers = players.length;

    const bannedPlayers = players.filter(
        (player) => player.banned_at != null
    ).length;

    const normalPlayers = totalPlayers - bannedPlayers;

    return (
        <div className="admin-dashboard">

            <header className="dashboard-header">

                <div className="dashboard-brand">
                    <ShieldCheck
                        size={36}
                        color="#38bdf8"
                    />

                    <div>
                        <h1>FairFPS ADMIN</h1>
                        <p>Security Management Console</p>
                    </div>
                </div>

                <button
                    className="dashboard-logout"
                    onClick={onLogout}
                >
                    <LogOut size={18} />
                    로그아웃
                </button>

            </header>

            <main className="dashboard-content">

                <div className="overview-header">
                    <div>
                        <h2>Overview</h2>
                        <p>플레이어 및 보안 상태 관리</p>
                    </div>

                    <div className="refresh-area">

                        <span className="muted">
                            {lastUpdated
                                ? `갱신: ${lastUpdated.toLocaleTimeString()}`
                                : '갱신 대기 중'}
                        </span>

                        <button
                            className="refresh-button"
                            onClick={refreshPlayers}
                        >
                            <RefreshCw size={16} />
                            새로고침
                        </button>

                    </div>
                </div>

                <div className="stat-grid">

                    <StatCard
                        title="등록 플레이어"
                        value={totalPlayers}
                        icon={Users}
                        color="#38bdf8"
                    />

                    <StatCard
                        title="정상 플레이어"
                        value={normalPlayers}
                        icon={UserCheck}
                        color="#4ade80"
                    />

                    <StatCard
                        title="밴된 플레이어"
                        value={bannedPlayers}
                        icon={Ban}
                        color="#f87171"
                    />

                </div>

                {error && (
                    <div className="dashboard-error">
                        {error}
                    </div>
                )}

                {notice && (
                    <div className="dashboard-notice">
                        {notice}
                    </div>
                )}

                <SecurityCharts
                    apiKey={apiKey}
                    onLogout={onLogout}
                />

                <PlayerTable
                    players={players}
                    onUnban={handleUnban}
                    pendingId={pendingId}
                />

                <SecurityLogs
                    apiKey={apiKey}
                    onLogout={onLogout}
                />

                <footer>
                    FairFPS Anti-Cheat Management System
                    · 2초 자동 갱신
                </footer>

            </main>
        </div>
    );
}