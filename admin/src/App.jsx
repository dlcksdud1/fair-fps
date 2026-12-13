import { useState, useCallback } from 'react';

import Login from './components/Login';
import Dashboard from './components/Dashboard';

import './App.css';

function App() {
    const [apiKey, setApiKey] = useState('');
    const [players, setPlayers] = useState([]);

    function handleLogin(key, playerList) {
        setApiKey(key);
        setPlayers(playerList);
    }

    const handleLogout = useCallback(() => {
        setApiKey('');
        setPlayers([]);
    }, []);

    if (!apiKey) {
        return (
            <Login onLogin={handleLogin} />
        );
    }

    return (
        <Dashboard
            apiKey={apiKey}
            initialPlayers={players}
            onLogout={handleLogout}
        />
    );
}

export default App;