import React, { useState, useEffect, useCallback, useMemo } from 'react';
// Firebase Imports for all services
import { initializeApp } from 'firebase/app';
import { getAuth, signInAnonymously, signInWithCustomToken, onAuthStateChanged } from 'firebase/auth';
import { getFirestore, doc, setDoc, getDoc, collection, onSnapshot, query, orderBy, serverTimestamp, runTransaction } from 'firebase/firestore';
import { LogOut, CheckCircle, XCircle, Loader2, Play, StopCircle, CornerDownRight, TrendingUp, TrendingDown, Clock, Lock, Unlock } from 'lucide-react';

// --- GLOBAL VARIABLES (Provided by Canvas Environment) ---
// Note: These variables are assumed to be defined by the environment
const appId = typeof __app_id !== 'undefined' ? __app_id : 'default-app-id';
const firebaseConfig = JSON.parse(typeof __firebase_config !== 'undefined' ? __firebase_config : '{}');
const initialAuthToken = typeof __initial_auth_token !== 'undefined' ? __initial_auth_token : null;

// --- CONFIGURATION ---
const SESSION_DOC_PATH = `/artifacts/${appId}/users/{userId}/neo_trader_data/session_data`;
const LOGS_COLLECTION_PATH = `/artifacts/${appId}/users/{userId}/logs`;

// --- API Client Simulation (MOCK IMPLEMENTATION) ---
// NOTE: In a production app, the functions below would use 'fetch' to call a 
// secure backend server which runs the Neo API Python SDK. Since we cannot 
// run Python directly, we simulate successful token generation and error handling.

const simulateLogin = async (credentials) => {
    // Basic validation
    if (!credentials.ucc || !credentials.mobile || credentials.totp.length !== 6 || credentials.mpin.length !== 6) {
        return { success: false, message: "Invalid credentials format." };
    }

    // Simulate successful API call response
    await new Promise(resolve => setTimeout(resolve, 1500)); 
    
    // Generate a secure mock token (replace with actual token retrieval from API)
    const mockToken = `MOCK_NEO_TOKEN_${Date.now()}_${Math.random().toString(36).substring(2)}`;
    
    return { 
        success: true, 
        message: "Login successful. Session token generated.", 
        token: mockToken 
    };
};

const simulateOrderPlacement = async (orderParams) => {
    // Simulate latency
    await new Promise(resolve => setTimeout(resolve, 500));
    
    // 90% chance of success for simulation
    if (Math.random() < 0.9) {
        return {
            success: true,
            orderId: `ORD${Date.now()}`,
            message: `Market ${orderParams.action} order placed for ${orderParams.quantity} lot(s) of ${orderParams.symbol}.`,
            ltp: (Math.random() * 100 + 100).toFixed(2), // Mock LTP
        };
    } else {
        return {
            success: false,
            message: "Order Rejected: Insufficient Margin (Simulated Error).",
            orderId: null,
        };
    }
};

// --- Firebase Context and Utility Functions ---

/**
 * Custom hook for initializing Firebase, handling authentication, and managing user state.
 */
const useFirebaseInit = () => {
    const [db, setDb] = useState(null);
    const [auth, setAuth] = useState(null);
    const [userId, setUserId] = useState(null);
    const [isAuthReady, setIsAuthReady] = useState(false);

    useEffect(() => {
        if (Object.keys(firebaseConfig).length === 0) {
            console.error("Firebase config is empty. Cannot initialize.");
            return;
        }

        const app = initializeApp(firebaseConfig);
        const firestore = getFirestore(app);
        const authentication = getAuth(app);
        
        setDb(firestore);
        setAuth(authentication);

        const unsubscribe = onAuthStateChanged(authentication, async (user) => {
            if (user) {
                setUserId(user.uid);
            } else {
                // If no user, sign in anonymously or with custom token
                try {
                    if (initialAuthToken) {
                        await signInWithCustomToken(authentication, initialAuthToken);
                    } else {
                        // Fallback to anonymous sign-in if token is missing (e.g., local development)
                        await signInAnonymously(authentication);
                    }
                } catch (error) {
                    console.error("Firebase Auth Error:", error);
                    // Generate temporary random ID if sign-in fails entirely
                    setUserId(crypto.randomUUID());
                }
            }
            setIsAuthReady(true);
        });

        // Cleanup subscription on component unmount
        return () => unsubscribe();
    }, []);

    return { db, auth, userId, isAuthReady };
};

/**
 * Utility function to create a new log entry in Firestore.
 */
const createLog = async (db, userId, type, message, details = {}) => {
    if (!db || !userId) return;

    try {
        const path = LOGS_COLLECTION_PATH.replace('{userId}', userId);
        const logsRef = collection(db, path);
        
        await setDoc(doc(logsRef), {
            type, // LOG, ORDER, STATUS
            message,
            timestamp: serverTimestamp(),
            ...details
        });
    } catch (error) {
        console.error("Error writing log to Firestore:", error);
    }
};


// --- React Components ---

const Button = ({ children, onClick, disabled, className, icon: Icon, loading = false, variant = 'primary' }) => {
    const baseStyle = "flex items-center justify-center space-x-2 px-4 py-2 text-sm font-medium rounded-lg transition-all duration-200 shadow-lg";
    
    let variantStyle = "";
    switch (variant) {
        case 'primary':
            variantStyle = "bg-indigo-600 hover:bg-indigo-700 text-white disabled:bg-indigo-400";
            break;
        case 'secondary':
            variantStyle = "bg-gray-200 hover:bg-gray-300 text-gray-800 disabled:bg-gray-100";
            break;
        case 'danger':
            variantStyle = "bg-red-600 hover:bg-red-700 text-white disabled:bg-red-400";
            break;
        case 'success':
            variantStyle = "bg-green-600 hover:bg-green-700 text-white disabled:bg-green-400";
            break;
        default:
            variantStyle = "bg-indigo-600 hover:bg-indigo-700 text-white disabled:bg-indigo-400";
    }

    return (
        <button
            onClick={onClick}
            disabled={disabled || loading}
            className={`${baseStyle} ${variantStyle} ${className}`}
        >
            {loading ? (
                <Loader2 className="h-4 w-4 animate-spin" />
            ) : Icon ? (
                <Icon className="h-4 w-4" />
            ) : null}
            <span>{children}</span>
        </button>
    );
};

const Card = ({ title, children, className }) => (
    <div className={`bg-white p-6 rounded-xl shadow-2xl transition-all duration-300 ${className}`}>
        {title && <h2 className="text-xl font-bold mb-4 border-b pb-2 text-gray-700">{title}</h2>}
        {children}
    </div>
);

const Input = ({ label, type = 'text', value, onChange, placeholder, className, disabled }) => (
    <div className="flex flex-col space-y-1">
        <label className="text-sm font-medium text-gray-600">{label}</label>
        <input
            type={type}
            value={value}
            onChange={onChange}
            placeholder={placeholder}
            disabled={disabled}
            className={`px-3 py-2 border border-gray-300 rounded-lg focus:ring-indigo-500 focus:border-indigo-500 transition-shadow disabled:bg-gray-50 ${className}`}
        />
    </div>
);


const App = () => {
    const { db, userId, isAuthReady } = useFirebaseInit();
    
    const [isAuthenticated, setIsAuthenticated] = useState(false);
    const [isLoading, setIsLoading] = useState(true);
    const [loginLoading, setLoginLoading] = useState(false);
    const [orderLoading, setOrderLoading] = useState(false);
    
    // Credentials State (Saved locally for form)
    const [credentials, setCredentials] = useState({ ucc: '', mobile: '', totp: '', mpin: '' });
    
    // Trading Parameters State
    const [params, setParams] = useState({
        indexName: 'NIFTY',
        lotSize: 50,
        slPercent: 0.30,
        targetPercent: 0.50,
    });

    // Order Placement State
    const [order, setOrder] = useState({
        symbol: 'NIFTY24DEC21500CE',
        action: 'BUY',
        quantity: 1, // in lots
        orderType: 'MKT'
    });
    
    const [logs, setLogs] = useState([]);
    
    // Helper to get dynamic session path
    const getSessionDocRef = useCallback(() => {
        if (!db || !userId) return null;
        const path = SESSION_DOC_PATH.replace('{userId}', userId);
        return doc(db, path);
    }, [db, userId]);

    // --- EFFECT 1: Load Session & Logs on Auth Ready ---
    useEffect(() => {
        if (!isAuthReady || !userId || !db) return;

        // 1. Load Session Token
        const loadSession = async () => {
            const sessionRef = getSessionDocRef();
            if (!sessionRef) {
                setIsLoading(false);
                return;
            }

            try {
                const sessionSnap = await getDoc(sessionRef);
                if (sessionSnap.exists() && sessionSnap.data().isAuthenticated) {
                    setIsAuthenticated(true);
                    createLog(db, userId, 'STATUS', 'Session token restored from Firestore. Ready to trade.', { token: sessionSnap.data().sessionToken });
                } else {
                    setIsAuthenticated(false);
                    createLog(db, userId, 'STATUS', 'No active session found. Please login.');
                }
            } catch (error) {
                console.error("Error loading session:", error);
                createLog(db, userId, 'ERROR', 'Error loading session data from Firestore.');
            } finally {
                setIsLoading(false);
            }
        };

        loadSession();

        // 2. Setup Real-Time Log Listener
        const logsPath = LOGS_COLLECTION_PATH.replace('{userId}', userId);
        const logsRef = collection(db, logsPath);
        const q = query(logsRef, orderBy('timestamp', 'desc'));

        const unsubscribeLogs = onSnapshot(q, (snapshot) => {
            const logEntries = snapshot.docs.map(doc => ({
                id: doc.id,
                ...doc.data(),
                timestamp: doc.data().timestamp?.toDate() || new Date(),
            }));
            setLogs(logEntries);
        }, (error) => {
            console.error("Error listening to logs:", error);
        });

        return () => {
            if (unsubscribeLogs) unsubscribeLogs();
        };

    }, [isAuthReady, userId, db, getSessionDocRef]);
    
    // --- Login Handlers ---
    const handleLogin = async (e) => {
        e.preventDefault();
        setLoginLoading(true);
        
        await createLog(db, userId, 'LOG', 'Attempting TOTP and MPIN login...');

        const result = await simulateLogin(credentials);
        
        if (result.success) {
            // Save session to Firestore via transaction for atomic update
            try {
                const sessionRef = getSessionDocRef();
                await setDoc(sessionRef, {
                    isAuthenticated: true,
                    sessionToken: result.token,
                    lastLoginTime: serverTimestamp(),
                    userId: userId,
                });
                
                setIsAuthenticated(true);
                await createLog(db, userId, 'STATUS', `✅ ${result.message}`, { token: result.token.substring(0, 20) + '...' });
            } catch (error) {
                await createLog(db, userId, 'ERROR', 'Login successful, but failed to save session to Firestore.');
            }
        } else {
            await createLog(db, userId, 'ERROR', `❌ Login Failed: ${result.message}`);
        }
        setLoginLoading(false);
    };

    const handleLogout = async () => {
        setLoginLoading(true);
        try {
            const sessionRef = getSessionDocRef();
            // Invalidate session in Firestore
            await updateDoc(sessionRef, {
                isAuthenticated: false,
                sessionToken: null,
            });
            setIsAuthenticated(false);
            await createLog(db, userId, 'STATUS', 'Logged out. Session terminated.');
        } catch (error) {
            await createLog(db, userId, 'ERROR', 'Logout failed to update session in Firestore.');
        } finally {
            setLoginLoading(false);
        }
    };
    
    // --- Order Handler ---
    const handlePlaceOrder = async () => {
        setOrderLoading(true);
        
        // Fetch the current session token before placing the order
        const sessionRef = getSessionDocRef();
        let currentToken = null;
        try {
            const sessionSnap = await getDoc(sessionRef);
            currentToken = sessionSnap.data()?.sessionToken;
            if (!currentToken) throw new Error("No active session token found.");
        } catch (error) {
            await createLog(db, userId, 'ERROR', `Order Aborted: ${error.message}`);
            setOrderLoading(false);
            return;
        }

        const orderParams = {
            ...order,
            lotSize: params.lotSize,
            token: currentToken
        };
        
        await createLog(db, userId, 'LOG', `Placing ${order.action} order...`, { symbol: order.symbol, quantity: order.quantity });

        const result = await simulateOrderPlacement(orderParams);

        if (result.success) {
            await createLog(db, userId, 'ORDER', `✅ Order SUCCESS: ${result.message}`, { 
                symbol: order.symbol, 
                action: order.action, 
                price: result.ltp, 
                orderId: result.orderId 
            });
        } else {
            await createLog(db, userId, 'ORDER', `❌ Order FAILED: ${result.message}`, { symbol: order.symbol, action: order.action });
        }
        
        setOrderLoading(false);
    };

    const renderLogIcon = (type) => {
        switch(type) {
            case 'ORDER': return <CornerDownRight className="h-4 w-4 text-indigo-500" />;
            case 'STATUS': return <Clock className="h-4 w-4 text-yellow-500" />;
            case 'ERROR': return <XCircle className="h-4 w-4 text-red-500" />;
            case 'LOG':
            default: return <CornerDownRight className="h-4 w-4 text-gray-400" />;
        }
    };
    
    if (!isAuthReady || isLoading) {
        return (
            <div className="flex justify-center items-center min-h-screen bg-gray-100">
                <Loader2 className="h-8 w-8 animate-spin text-indigo-500" />
                <span className="ml-3 text-lg font-medium text-gray-600">Loading Session...</span>
            </div>
        );
    }
    
    return (
        <div className="min-h-screen bg-gray-50 p-4 md:p-8 font-sans">
            <header className="mb-8 text-center">
                <h1 className="text-3xl font-extrabold text-gray-800">Kotak Neo Algo Trader UI</h1>
                <p className="text-gray-500 mt-1">Persistent Session & Trading Interface (using Firestore for token persistence)</p>
                <p className="text-xs text-indigo-500 mt-2">Current User ID (for collaboration): <span className="font-mono bg-indigo-100 p-1 rounded-md">{userId}</span></p>
            </header>

            <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 mb-8">
                {/* --- 1. Authentication Card --- */}
                <Card title="Session Control" className="lg:col-span-1">
                    <div className="flex items-center justify-between mb-4 pb-2 border-b">
                        <span className="font-semibold text-gray-700">Status:</span>
                        {isAuthenticated ? (
                            <span className="flex items-center text-green-600 font-bold">
                                <Unlock className="h-5 w-5 mr-2" /> ACTIVE
                            </span>
                        ) : (
                            <span className="flex items-center text-red-600 font-bold">
                                <Lock className="h-5 w-5 mr-2" /> INACTIVE
                            </span>
                        )}
                    </div>
                    
                    {isAuthenticated ? (
                        <div className="text-center">
                            <p className="text-sm text-gray-600 mb-4">You are logged in. The session token is stored and reused.</p>
                            <Button 
                                onClick={handleLogout} 
                                disabled={loginLoading}
                                loading={loginLoading}
                                icon={LogOut}
                                variant="danger"
                                className="w-full"
                            >
                                Logout & Invalidate Session
                            </Button>
                        </div>
                    ) : (
                        <form onSubmit={handleLogin} className="space-y-4">
                            <Input label="UCC" value={credentials.ucc} onChange={(e) => setCredentials(p => ({ ...p, ucc: e.target.value }))} placeholder="Client UCC" required />
                            <Input label="Mobile" value={credentials.mobile} onChange={(e) => setCredentials(p => ({ ...p, mobile: e.target.value }))} placeholder="Mobile Number" required />
                            <div className="grid grid-cols-2 gap-4">
                                <Input label="TOTP" type="password" value={credentials.totp} onChange={(e) => setCredentials(p => ({ ...p, totp: e.target.value.slice(0, 6) }))} placeholder="6-digit TOTP" maxLength={6} required />
                                <Input label="MPIN" type="password" value={credentials.mpin} onChange={(e) => setCredentials(p => ({ ...p, mpin: e.target.value.slice(0, 6) }))} placeholder="6-digit MPIN" maxLength={6} required />
                            </div>
                            <Button 
                                type="submit" 
                                disabled={loginLoading} 
                                loading={loginLoading}
                                icon={Play}
                                className="w-full"
                            >
                                Login & Start Session
                            </Button>
                        </form>
                    )}
                </Card>

                {/* --- 2. Trading Parameters Card --- */}
                <Card title="Algo Parameters" className="lg:col-span-1">
                    <div className="space-y-4">
                        <Input 
                            label="Index Name" 
                            value={params.indexName} 
                            onChange={(e) => setParams(p => ({ ...p, indexName: e.target.value.toUpperCase() }))} 
                            placeholder="NIFTY or BANKNIFTY" 
                            disabled={!isAuthenticated}
                        />
                        <Input 
                            label="Lot Size" 
                            type="number" 
                            value={params.lotSize} 
                            onChange={(e) => setParams(p => ({ ...p, lotSize: Number(e.target.value) }))} 
                            placeholder="e.g., 50 for NIFTY" 
                            disabled={!isAuthenticated}
                        />
                        <Input 
                            label="Stop Loss (%)" 
                            type="number" 
                            value={params.slPercent} 
                            onChange={(e) => setParams(p => ({ ...p, slPercent: Number(e.target.value) }))} 
                            placeholder="e.g., 0.30 (30%)" 
                            step="0.01"
                            disabled={!isAuthenticated}
                        />
                        <Input 
                            label="Target (%)" 
                            type="number" 
                            value={params.targetPercent} 
                            onChange={(e) => setParams(p => ({ ...p, targetPercent: Number(e.target.value) }))} 
                            placeholder="e.g., 0.50 (50%)" 
                            step="0.01"
                            disabled={!isAuthenticated}
                        />
                    </div>
                </Card>

                {/* --- 3. Manual Order Placement Card --- */}
                <Card title="Manual Order Placement" className="lg:col-span-1">
                    <div className="space-y-4">
                        <Input 
                            label="Trading Symbol" 
                            value={order.symbol} 
                            onChange={(e) => setOrder(p => ({ ...p, symbol: e.target.value.toUpperCase() }))} 
                            placeholder="NIFTY24DEC21500CE" 
                            disabled={!isAuthenticated || orderLoading}
                        />
                        <div className="grid grid-cols-2 gap-4">
                            <Input 
                                label="Quantity (Lots)" 
                                type="number" 
                                value={order.quantity} 
                                onChange={(e) => setOrder(p => ({ ...p, quantity: Number(e.target.value) }))} 
                                disabled={!isAuthenticated || orderLoading}
                            />
                            <div className="flex flex-col space-y-1">
                                <label className="text-sm font-medium text-gray-600">Action</label>
                                <select
                                    value={order.action}
                                    onChange={(e) => setOrder(p => ({ ...p, action: e.target.value }))}
                                    disabled={!isAuthenticated || orderLoading}
                                    className="px-3 py-2 border border-gray-300 rounded-lg focus:ring-indigo-500 focus:border-indigo-500 transition-shadow disabled:bg-gray-50"
                                >
                                    <option value="BUY">BUY</option>
                                    <option value="SELL">SELL</option>
                                </select>
                            </div>
                        </div>
                        <Input 
                            label="Order Type" 
                            value={order.orderType} 
                            disabled={true} 
                            className="bg-gray-50" 
                        />
                        <Button 
                            onClick={handlePlaceOrder} 
                            disabled={!isAuthenticated || orderLoading || !order.symbol || order.quantity <= 0}
                            loading={orderLoading}
                            icon={order.action === 'BUY' ? TrendingUp : TrendingDown}
                            variant={order.action === 'BUY' ? 'success' : 'danger'}
                            className="w-full"
                        >
                            Place Market {order.action} Order
                        </Button>
                    </div>
                </Card>
            </div>

            {/* --- 4. Log and Order History --- */}
            <Card title="Real-Time Log & Order History" className="lg:col-span-3">
                <div className="h-96 overflow-y-scroll bg-gray-800 p-4 rounded-xl shadow-inner font-mono text-white text-sm">
                    {logs.length === 0 ? (
                        <p className="text-gray-500 text-center py-4">Waiting for first action or log entry...</p>
                    ) : (
                        logs.map((log) => (
                            <div key={log.id} className={`flex items-start py-1 border-b border-gray-700 last:border-b-0 ${log.type === 'ERROR' ? 'text-red-300' : log.type === 'ORDER' ? 'text-indigo-300' : 'text-gray-300'}`}>
                                <span className="flex-shrink-0 mr-2 mt-0.5">{renderLogIcon(log.type)}</span>
                                <span className="flex-shrink-0 w-28 text-gray-500">
                                    [{log.timestamp.toLocaleTimeString()}]
                                </span>
                                <div className="flex-grow">
                                    {log.message} 
                                    {log.symbol && <span className="ml-2 px-2 py-0.5 bg-gray-700 rounded-full text-xs text-indigo-400">{log.symbol}</span>}
                                    {log.orderId && <span className="ml-2 px-2 py-0.5 bg-gray-700 rounded-full text-xs text-green-400">ID:{log.orderId}</span>}
                                </div>
                            </div>
                        ))
                    )}
                </div>
            </Card>
        </div>
    );
};

export default App;