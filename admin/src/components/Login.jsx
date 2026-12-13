import { useState } from 'react';
import {
    ShieldCheck,
    Eye,
    EyeOff,
    Lock
} from 'lucide-react';

import { getPlayers } from '../api/adminApi';

export default function Login({ onLogin }) {
    const [apiKey, setApiKey] = useState('');
    const [showKey, setShowKey] = useState(false);
    const [error, setError] = useState('');
    const [loading, setLoading] = useState(false);

    async function handleLogin(e) {
        e.preventDefault();
        setError('');

        if (!apiKey.trim()) {
            setError('관리자 키를 입력하세요.');
            return;
        }

        setLoading(true);

        try {
            const key = apiKey.trim();
            const players = await getPlayers(key);

            onLogin(key, players);

        } catch (err) {
            if (err.response?.status === 401) {
                setError('잘못된 관리자 키입니다.');
            } else {
                setError('서버 연결에 실패했습니다.');
            }
        } finally {
            setLoading(false);
        }
    }

    return (
        <div className="login-page">
            <div className="login-container">

                <div className="login-header">
                    <div className="shield-icon">
                        <ShieldCheck size={48} />
                    </div>

                    <h1>FairFPS ADMIN</h1>
                    <p>Anti-Cheat Management System</p>
                </div>

                <form
                    className="login-card"
                    onSubmit={handleLogin}
                >
                    <h2>관리자 로그인</h2>

                    <p className="login-description">
                        관리자 시스템에 접근하려면
                        인증이 필요합니다.
                    </p>

                    <label htmlFor="api-key">
                        Admin API Key
                    </label>

                    <div className="input-group">
                        <input
                            id="api-key"
                            type={showKey ? 'text' : 'password'}
                            value={apiKey}
                            onChange={(e) =>
                                setApiKey(e.target.value)
                            }
                            placeholder="관리자 키를 입력하세요"
                            autoComplete="off"
                        />

                        <button
                            type="button"
                            className="eye-button"
                            aria-label="관리자 키 표시 전환"
                            onClick={() =>
                                setShowKey(!showKey)
                            }
                        >
                            {showKey
                                ? <EyeOff size={20} />
                                : <Eye size={20} />
                            }
                        </button>
                    </div>

                    {error && (
                        <div className="error-message">
                            {error}
                        </div>
                    )}

                    <button
                        type="submit"
                        className="login-button"
                        disabled={loading}
                    >
                        {loading
                            ? '인증 중...'
                            : '관리자 로그인'
                        }
                    </button>

                    <div className="security-notice">
                        <Lock size={14} />
                        Authorized personnel only
                    </div>
                </form>

                <footer>
                    FairFPS Security System v1.0
                </footer>

            </div>
        </div>
    );
}