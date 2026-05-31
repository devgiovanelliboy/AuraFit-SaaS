import React, { useEffect, useState, useCallback } from 'react';
import {
  View, Text, StyleSheet, ScrollView, TouchableOpacity, RefreshControl,
  ActivityIndicator, Alert,
} from 'react-native';
import { useAuth } from '../contexts/AuthContext';
import api from '../services/api';

export default function AlunoHomeScreen({ navigation }) {
  const { user, logout } = useAuth();
  const [treinoAtivo, setTreinoAtivo] = useState(null);
  const [personalNome, setPersonalNome] = useState('');
  const [refreshing, setRefreshing] = useState(false);

  const loadData = useCallback(async () => {
    try {
      const [treinoData] = await Promise.all([
        api.treinoAtivo(),
      ]);
      setTreinoAtivo(treinoData.treino);
    } catch (e) {
      // ignore
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const onRefresh = async () => {
    setRefreshing(true);
    await loadData();
    setRefreshing(false);
  };

  async function handleLogout() {
    Alert.alert('Sair', 'Tem certeza?', [
      { text: 'Cancelar', style: 'cancel' },
      { text: 'Sair', onPress: logout },
    ]);
  }

  return (
    <ScrollView
      style={styles.container}
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} />}
    >
      <View style={styles.header}>
        <View>
          <Text style={styles.greeting}>Olá, {user?.nome}!</Text>
          <Text style={styles.role}>Aluno</Text>
        </View>
        <TouchableOpacity onPress={handleLogout} style={styles.logoutBtn}>
          <Text style={styles.logoutText}>Sair</Text>
        </TouchableOpacity>
      </View>

      {treinoAtivo ? (
        <View style={styles.card}>
          <Text style={styles.cardTitle}>✅ Treino Ativo</Text>
          <Text style={styles.cardInfo}>🎯 {treinoAtivo.objetivo}</Text>
          <Text style={styles.cardInfo}>📍 Foco: {treinoAtivo.foco}</Text>
          <Text style={styles.cardInfo}>📅 Válido até: {treinoAtivo.data_validade}</Text>
          <TouchableOpacity
            style={styles.cardButton}
            onPress={() => navigation.navigate('Treinos')}
          >
            <Text style={styles.cardButtonText}>Ver Treinos</Text>
          </TouchableOpacity>
        </View>
      ) : (
        <View style={styles.card}>
          <Text style={styles.cardTitle}>⏳ Sem treino ativo</Text>
          <Text style={styles.cardInfo}>
            Seu personal trainer ainda não aprovou um treino para você.
          </Text>
        </View>
      )}

      <View style={styles.quickActions}>
        <TouchableOpacity
          style={styles.actionBtn}
          onPress={() => navigation.navigate('Treinos')}
        >
          <Text style={styles.actionIcon}>💪</Text>
          <Text style={styles.actionText}>Iniciar Treino</Text>
        </TouchableOpacity>
        <TouchableOpacity
          style={styles.actionBtn}
          onPress={() => navigation.navigate('Progresso')}
        >
          <Text style={styles.actionIcon}>📊</Text>
          <Text style={styles.actionText}>Progresso</Text>
        </TouchableOpacity>
        <TouchableOpacity
          style={styles.actionBtn}
          onPress={() => navigation.navigate('Agenda')}
        >
          <Text style={styles.actionIcon}>📅</Text>
          <Text style={styles.actionText}>Agenda</Text>
        </TouchableOpacity>
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#1a1a2e' },
  header: {
    flexDirection: 'row', justifyContent: 'space-between',
    alignItems: 'center', padding: 20, paddingTop: 16,
  },
  greeting: { fontSize: 24, fontWeight: 'bold', color: '#fff' },
  role: { fontSize: 14, color: '#888', marginTop: 4 },
  logoutBtn: { backgroundColor: '#e94560', padding: 10, borderRadius: 8 },
  logoutText: { color: '#fff', fontWeight: 'bold' },
  card: {
    backgroundColor: '#16213e', margin: 16, borderRadius: 16,
    padding: 20, borderWidth: 1, borderColor: '#0f3460',
  },
  cardTitle: { fontSize: 18, fontWeight: 'bold', color: '#e94560', marginBottom: 12 },
  cardInfo: { fontSize: 14, color: '#ccc', marginBottom: 6 },
  cardButton: {
    backgroundColor: '#e94560', borderRadius: 10, padding: 12,
    alignItems: 'center', marginTop: 12,
  },
  cardButtonText: { color: '#fff', fontWeight: 'bold', fontSize: 15 },
  quickActions: {
    flexDirection: 'row', justifyContent: 'space-around',
    paddingHorizontal: 16, marginTop: 8, marginBottom: 24,
  },
  actionBtn: {
    backgroundColor: '#16213e', borderRadius: 16, padding: 16,
    alignItems: 'center', width: '30%', borderWidth: 1, borderColor: '#0f3460',
  },
  actionIcon: { fontSize: 28, marginBottom: 8 },
  actionText: { color: '#fff', fontSize: 12, textAlign: 'center' },
});
