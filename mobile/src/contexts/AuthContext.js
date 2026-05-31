import React, { createContext, useContext, useState, useEffect } from 'react';
import AsyncStorage from '@react-native-async-storage/async-storage';
import api from '../services/api';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    loadUser();
  }, []);

  async function loadUser() {
    try {
      const token = await AsyncStorage.getItem('@token');
      const userData = await AsyncStorage.getItem('@user');
      if (token && userData) {
        setUser(JSON.parse(userData));
      }
    } catch (e) {
      // ignore
    } finally {
      setLoading(false);
    }
  }

  async function login(email, senha) {
    const data = await api.login(email, senha);
    await AsyncStorage.setItem('@token', data.token);
    await AsyncStorage.setItem('@user', JSON.stringify(data.usuario));
    setUser(data.usuario);
    return data;
  }

  async function cadastrar(dados) {
    return await api.cadastrar(dados);
  }

  async function logout() {
    await AsyncStorage.removeItem('@token');
    await AsyncStorage.removeItem('@user');
    setUser(null);
  }

  return (
    <AuthContext.Provider value={{ user, loading, login, cadastrar, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) throw new Error('useAuth must be used within AuthProvider');
  return context;
}
