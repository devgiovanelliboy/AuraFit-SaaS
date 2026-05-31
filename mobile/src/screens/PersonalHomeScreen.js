import React, { useEffect, useState, useCallback } from 'react';
import {
  View, Text, StyleSheet, ScrollView, TouchableOpacity,
  RefreshControl, Alert,
} from 'react-native';
import { useAuth } from '../contexts/AuthContext';
import api from '../services/api';

export default function PersonalHomeScreen({ navigation }) {
  const { user, logout } = useAuth();
  const [alunos, setAlunos] = useState([]);
  const [pendentes, setPendentes] = useState([]);

  const load = useCallback(async () => {
    try {
      const data = await api.personalAlunos();
      setAlunos(data.alunos);
      setPendentes(data.pendentes);
    } catch (e) {
      // ignore
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  function handleLogout() {
    Alert.alert('Sair', 'Tem certeza?', [
      { text: 'Cancelar', style: 'cancel' },
      { text: 'Sair', onPress: logout },
    ]);
  }

  return (
    <ScrollView style={styles.container}>
      <View style={styles.header}>
        <View>
          <Text style={styles.greeting}>Olá, {user?.nome}!</Text>
          <Text style={styles.role}>Personal Trainer</Text>
        </View>
        <TouchableOpacity onPress={handleLogout} style={styles.logoutBtn}>
          <Text style={styles.logoutText}>Sair</Text>
        </TouchableOpacity>
      </View>

      {pendentes.length > 0 && (
        <View style={styles.alertCard}>
          <Text style={styles.alertTitle}>⚠️ Treinos Pendentes</Text>
          {pendentes.map((p, i) => (
            <Text key={i} style={styles.alertText}>
              {p.nome} {p.sobrenome} - {p.objetivo}
            </Text>
          ))}
          <TouchableOpacity
            style={styles.alertBtn}
            onPress={() => navigation.navigate('PersonalAlunos')}
          >
            <Text style={styles.alertBtnText}>Revisar</Text>
          </TouchableOpacity>
        </View>
      )}

      <View style={styles.statsRow}>
        <View style={styles.statCard}>
          <Text style={styles.statNumber}>{alunos.length}</Text>
          <Text style={styles.statLabel}>Alunos</Text>
        </View>
        <View style={styles.statCard}>
          <Text style={styles.statNumber}>{pendentes.length}</Text>
          <Text style={styles.statLabel}>Pendentes</Text>
        </View>
      </View>

      <View style={styles.quickActions}>
        <TouchableOpacity
          style={styles.actionBtn}
          onPress={() => navigation.navigate('PersonalAlunos')}
        >
          <Text style={styles.actionIcon}>👥</Text>
          <Text style={styles.actionText}>Gerenciar Alunos</Text>
        </TouchableOpacity>
        <TouchableOpacity
          style={styles.actionBtn}
          onPress={() => navigation.navigate('PersonalAgenda')}
        >
          <Text style={styles.actionIcon}>📅</Text>
          <Text style={styles.actionText}>Minha Agenda</Text>
        </TouchableOpacity>
      </View>

      <Text style={styles.sectionTitle}>Meus Alunos</Text>
      {alunos.length === 0 ? (
        <Text style={styles.empty}>Nenhum aluno vinculado</Text>
      ) : (
        alunos.slice(0, 5).map((a, i) => (
          <TouchableOpacity
            key={i}
            style={styles.alunoCard}
            onPress={() => navigation.navigate('PersonalAlunos', { aluno: a })}
          >
            <Text style={styles.alunoName}>{a.nome} {a.sobrenome}</Text>
            <Text style={styles.alunoInfo}>
              {a.objetivo || 'Sem treino'} | {a.nivel || '-'}
            </Text>
          </TouchableOpacity>
        ))
      )}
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
  alertCard: {
    backgroundColor: '#16213e', margin: 16, borderRadius: 12,
    padding: 16, borderWidth: 1, borderColor: '#e94560',
  },
  alertTitle: { color: '#e94560', fontSize: 16, fontWeight: 'bold', marginBottom: 8 },
  alertText: { color: '#ccc', fontSize: 13, marginBottom: 4 },
  alertBtn: { backgroundColor: '#e94560', borderRadius: 8, padding: 10, alignItems: 'center', marginTop: 8 },
  alertBtnText: { color: '#fff', fontWeight: 'bold' },
  statsRow: { flexDirection: 'row', paddingHorizontal: 16, gap: 12, marginBottom: 16 },
  statCard: {
    flex: 1, backgroundColor: '#16213e', borderRadius: 12, padding: 16,
    alignItems: 'center', borderWidth: 1, borderColor: '#0f3460',
  },
  statNumber: { fontSize: 32, fontWeight: 'bold', color: '#e94560' },
  statLabel: { color: '#888', fontSize: 13, marginTop: 4 },
  quickActions: { flexDirection: 'row', paddingHorizontal: 16, gap: 12, marginBottom: 16 },
  actionBtn: {
    flex: 1, backgroundColor: '#16213e', borderRadius: 12, padding: 16,
    alignItems: 'center', borderWidth: 1, borderColor: '#0f3460',
  },
  actionIcon: { fontSize: 24, marginBottom: 6 },
  actionText: { color: '#fff', fontSize: 12, textAlign: 'center' },
  sectionTitle: { fontSize: 18, fontWeight: 'bold', color: '#fff', margin: 16, marginBottom: 8 },
  empty: { color: '#888', textAlign: 'center', marginTop: 20 },
  alunoCard: {
    backgroundColor: '#16213e', marginHorizontal: 16, marginBottom: 8,
    borderRadius: 12, padding: 14, borderWidth: 1, borderColor: '#0f3460',
  },
  alunoName: { color: '#fff', fontWeight: 'bold', fontSize: 15 },
  alunoInfo: { color: '#888', fontSize: 12, marginTop: 4 },
});
