import { useState } from 'react';
import { Search, ShieldCheck } from 'lucide-react';

export default function PlayerTable({
    players,
    onUnban,
    pendingId
}) {
    const [search, setSearch] = useState('');

    const keyword = search.trim().toLowerCase();

    const filteredPlayers = players.filter((player) =>
        (player.display_name ?? '')
            .toLowerCase()
            .includes(keyword) ||
        (player.session_id ?? '')
            .toLowerCase()
            .includes(keyword)
    );

    return (
        <section className="panel">

            <div className="panel-header">
                <h2>플레이어 관리</h2>
                <span className="muted">
                    {filteredPlayers.length}명
                </span>
            </div>

            <div className="search-box">
                <Search size={18} />

                <input
                    type="text"
                    placeholder="닉네임 또는 세션 ID 검색"
                    value={search}
                    onChange={(e) =>
                        setSearch(e.target.value)
                    }
                />
            </div>

            <div className="table-wrapper">
                <table className="player-table">
                    <thead>
                        <tr>
                            <th>닉네임</th>
                            <th>세션 ID</th>
                            <th>IP 주소</th>
                            <th>마지막 접속</th>
                            <th>상태</th>
                            <th>밴 사유</th>
                            <th>관리</th>
                        </tr>
                    </thead>

                    <tbody>
                        {filteredPlayers.map((player) => {
                            const banned =
                                player.banned_at != null;

                            return (
                                <tr key={player.session_id}>

                                    <td className="player-name">
                                        {player.display_name}
                                    </td>

                                    <td
                                        className="session-id"
                                        title={player.session_id}
                                    >
                                        {player.session_id.slice(0, 8)}...
                                    </td>

                                    <td>
                                        {player.last_ip || '-'}
                                    </td>

                                    <td>
                                        {player.last_seen || '-'}
                                    </td>

                                    <td>
                                        <span className={
                                            banned
                                                ? 'status banned'
                                                : 'status normal'
                                        }>
                                            {banned
                                                ? 'BANNED'
                                                : 'NORMAL'}
                                        </span>
                                    </td>

                                    <td>
                                        {player.ban_reason || '-'}
                                    </td>

                                    <td>
                                        {banned ? (
                                            <button
                                                className="unban-button"
                                                disabled={pendingId !== null}
                                                onClick={() =>
                                                    onUnban(player)
                                                }
                                            >
                                                <ShieldCheck size={16} />

                                                {pendingId === player.session_id
                                                    ? '처리 중...'
                                                    : '밴 해제'}
                                            </button>
                                        ) : (
                                            <span className="muted">
                                                -
                                            </span>
                                        )}
                                    </td>

                                </tr>
                            );
                        })}

                        {filteredPlayers.length === 0 && (
                            <tr>
                                <td
                                    colSpan={7}
                                    className="empty-table"
                                >
                                    플레이어가 없습니다.
                                </td>
                            </tr>
                        )}
                    </tbody>
                </table>
            </div>
        </section>
    );
}