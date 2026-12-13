import { useState, useEffect } from 'react';

import {
    BarChart,
    Bar,
    LineChart,
    Line,
    XAxis,
    YAxis,
    CartesianGrid,
    Tooltip,
    ResponsiveContainer,
    Cell
} from 'recharts';

import {
    ShieldAlert,
    Ban,
    ShieldCheck,
    BarChart3,
    Activity
} from 'lucide-react';

import { getStats } from '../api/adminApi';
import StatCard from './StatCard';

const COLORS = [
    '#38bdf8',
    '#f87171',
    '#fbbf24',
    '#a78bfa',
    '#4ade80',
    '#fb923c'
];

const tooltipStyle = {
    backgroundColor: '#111827',
    border: '1px solid #334155',
    borderRadius: '8px',
    color: '#f1f5f9'
};

function formatHour(value) {
    return new Date(value).toLocaleTimeString(
        'ko-KR',
        {
            hour: '2-digit',
            minute: '2-digit',
            hour12: false
        }
    );
}

export default function SecurityCharts({
    apiKey,
    onLogout
}) {
    const [stats, setStats] = useState(null);
    const [error, setError] = useState('');

    useEffect(() => {
        let active = true;
        let timer;

        async function refreshStats() {
            try {
                const data = await getStats(apiKey);

                if (active) {
                    setStats(data);
                    setError('');
                }

            } catch (err) {
                if (!active) return;

                if (err.response?.status === 401) {
                    onLogout();
                    return;
                }

                setError(
                    '보안 통계를 불러오지 못했습니다.'
                );

            } finally {
                if (active) {
                    timer = setTimeout(
                        refreshStats,
                        2000
                    );
                }
            }
        }

        refreshStats();

        return () => {
            active = false;
            clearTimeout(timer);
        };

    }, [apiKey, onLogout]);

    if (!stats) {
        return (
            <section className="panel">
                {error || '보안 통계 불러오는 중...'}
            </section>
        );
    }

    return (
        <section className="security-charts">

            <div className="stat-grid">

                <StatCard
                    title="누적 치트 탐지"
                    value={stats.total_detections}
                    icon={ShieldAlert}
                    color="#fbbf24"
                />

                <StatCard
                    title="누적 밴 횟수"
                    value={stats.total_bans}
                    icon={Ban}
                    color="#f87171"
                />

                <StatCard
                    title="누적 밴 해제"
                    value={stats.total_unbans}
                    icon={ShieldCheck}
                    color="#4ade80"
                />

            </div>

            {error && (
                <div className="dashboard-error">
                    {error}
                </div>
            )}

            <div className="chart-grid">

                {/* 치트 유형별 막대그래프 */}
                <section className="panel chart-panel">

                    <h2 className="chart-title">
                        <BarChart3 size={22} />
                        치트 탐지 유형
                    </h2>

                    <p className="chart-description">
                        서버 검증 위반 유형별 누적 탐지 횟수
                    </p>

                    <div className="chart-container">

                        {stats.cheat_types.length === 0 ? (
                            <div className="chart-empty">
                                치트 탐지 기록이 없습니다.
                            </div>
                        ) : (
                            <ResponsiveContainer
                                width="100%"
                                height="100%"
                            >
                                <BarChart
                                    data={stats.cheat_types}
                                    layout="vertical"
                                    margin={{
                                        top: 10,
                                        right: 20,
                                        left: 10,
                                        bottom: 10
                                    }}
                                >
                                    <CartesianGrid
                                        stroke="#334155"
                                        strokeDasharray="3 3"
                                        horizontal={false}
                                    />

                                    <XAxis
                                        type="number"
                                        stroke="#94a3b8"
                                        allowDecimals={false}
                                    />

                                    <YAxis
                                        type="category"
                                        dataKey="name"
                                        width={140}
                                        stroke="#94a3b8"
                                        tick={{ fontSize: 12 }}
                                    />

                                    <Tooltip
                                        contentStyle={tooltipStyle}
                                        labelStyle={{
                                            color: '#f1f5f9'
                                        }}
                                        cursor={{
                                            fill: '#ffffff08'
                                        }}
                                    />

                                    <Bar
                                        dataKey="count"
                                        name="탐지 횟수"
                                        radius={[0, 5, 5, 0]}
                                        isAnimationActive={false}
                                    >
                                        {stats.cheat_types.map(
                                            (entry, index) => (
                                                <Cell
                                                    key={entry.name}
                                                    fill={
                                                        COLORS[
                                                            index %
                                                            COLORS.length
                                                        ]
                                                    }
                                                />
                                            )
                                        )}
                                    </Bar>

                                </BarChart>
                            </ResponsiveContainer>
                        )}

                    </div>

                </section>

                {/* 시간대별 탐지 추이 */}
                <section className="panel chart-panel">

                    <h2 className="chart-title">
                        <Activity size={22} />
                        시간대별 탐지 추이
                    </h2>

                    <p className="chart-description">
                        현재 시간 포함 최근 24개 시간 구간
                    </p>

                    <div className="chart-container">

                        <ResponsiveContainer
                            width="100%"
                            height="100%"
                        >
                            <LineChart
                                data={stats.hourly_detections}
                                margin={{
                                    top: 10,
                                    right: 20,
                                    left: 0,
                                    bottom: 10
                                }}
                            >
                                <CartesianGrid
                                    stroke="#334155"
                                    strokeDasharray="3 3"
                                />

                                <XAxis
                                    dataKey="hour"
                                    tickFormatter={formatHour}
                                    stroke="#94a3b8"
                                    tick={{ fontSize: 11 }}
                                    interval={3}
                                />

                                <YAxis
                                    stroke="#94a3b8"
                                    allowDecimals={false}
                                />

                                <Tooltip
                                    contentStyle={tooltipStyle}
                                    labelFormatter={(value) =>
                                        new Date(value)
                                            .toLocaleString('ko-KR')
                                    }
                                    labelStyle={{
                                        color: '#f1f5f9'
                                    }}
                                />

                                <Line
                                    type="linear"
                                    dataKey="count"
                                    name="탐지 횟수"
                                    stroke="#38bdf8"
                                    strokeWidth={3}
                                    dot={{ r: 3 }}
                                    activeDot={{ r: 6 }}
                                    isAnimationActive={false}
                                />

                            </LineChart>
                        </ResponsiveContainer>

                    </div>

                </section>

            </div>

        </section>
    );
}