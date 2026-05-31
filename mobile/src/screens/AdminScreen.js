import React, { useEffect, useState, useCallback } from 'react';
import {
  View, Text, StyleSheet, ScrollView, TouchableOpacity,
  RefreshControl, ActivityIndicator, Alert,
} from 'react-native';
import { useAuth } from '../contexts/AuthContext';
import api from '../services/api';

export default function AdminScreen() {
  const { user, logout } = useAuth();
  const [data, setData] = useState({ estrutura: [], orfaos: [] });
  const [refreshing, setRefreshing] = useState(false);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    try {
      const result = await api.adminPersonais();
      setData(result);
    } catch (e) {
      // ignore
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const onRefresh = async () => {
    setRefreshing(true);
    await load();
    setRefreshing(false);
  };

  function handleLogout() {
    Alert.alert('Sair', 'Tem certeza?', [
      { text: 'Cancelar', style: 'cancel' },
      { text: 'Sair', onPress: logout },
    ]);
  }

  async function handleVincular(emailAluno, emailPersonal) {
    try {
      await api.adminVincularAluno(emailAluno, emailPersonal);
      Alert.alert('Sucesso', 'Aluno vinculado!');
      load();
    } catch (e) {
      Alert.alert('Erro', e.message);
    }
  }

  if (loading) {
    return (
      <View style={styles.center}>
        <ActivityIndicator size="large" color="#e94560" />
      </View>
    );
  }

  return (
    <ScrollView
      style={styles.container}
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} />}
    >
      <View style={styles.header}>
        <View>
          <Text style={styles.greeting}>Admin: {user?.nome}</Text>
          <Text style={styles.role}>Painel de Controle</Text>
        </View>
        <TouchableOpacity onPress={handleLogout} style={styles.logoutBtn}>
          <Text style={styles.logoutText}>Sair</Text>
        </TouchableOpacity>
      </View>

      {data.estrutura.map((item, i) => (
        <View key={i} style={styles.personalSection}>
          <Text style={styles.personalName}>👤 {item.personal.nome} {item.personal.sobrenome}</Text>
          <Text style={styles.personalEmail}>{item.personal.email}</Text>
          {item.alunos.length > 0 ? (
            item.alunos.map((a, j) => (
              <View key={j} style={styles.alunoItem}>
                <Text style={styles.alunoName}>🎯 {a.nome} {a.sobrenome}</Text>
              </View>
            ))
          ) : (
            <Text style={styles.noAlunos}>Nenhum aluno vinculado</Text>
          )}
        </View>
      ))}

      {data.orfaos.length > 0 && (
        <>
          <Text style={styles.sectionTitle}>👥 Alunos sem Personal</Text>
          {data.orfaos.map((o, i) => (
            <View key={i} style={styles.orfaCard}>
              <Text style={styles.orfaName}>{o.nome} {o.sobrenome}</Text>
              <Text style={styles.orfaEmail}>{o.email}</Text>
            </View>
          ))}
        </>
      )}
      <View style={{ height: 40 }} />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#1a1a2e' },
  center: { flex: 1, backgroundColor: '#1a1a2e', justifyContent: 'center', alignItems: 'center' },
  header: {
    flexDirection: 'row', justifyContent: 'space-between',
    alignItems: 'center', padding: 20, paddingTop: 16,
  },
  greeting: { fontSize: 20, fontWeight: 'bold', color: '#fff' },
  role: { fontSize: 14, color: '#888', marginTop: 4 },
  logoutBtn: { backgroundColor: '#e94560', padding: 10, borderRadius: 8 },
  logoutText: { color: '#fff', fontWeight: 'bold' },
  personalSection: {
    backgroundColor: '#16213e', margin: 16, marginTop: 8, marginBottom: 8,
    borderRadius: 12, padding: 16, borderWidth: 1, borderColor: '#0f3460',
  },
  personalName: { color: '#e94560', fontSize: 16, fontWeight: 'bold' },
  personalEmail: { color: '#888', fontSize: 12, marginBottom: 12 },
  alunoItem: {
    backgroundColor: '#1a1a2e', borderRadius: 8, padding: 10,
    marginBottom: 6, borderWidth: 1, borderColor: '#0f3460',
  },
  alunoName: { color: '#ccc', fontSize: 14 },
  noAlunos: { color: '#555', fontStyle: 'italic', fontSize: 13 },
  sectionTitle: { fontSize: 18, fontWeight: 'bold', color: '#fff', margin: 16, marginBottom: 8 },
  orfaCard: {
    backgroundColor: '#16213e', marginHorizontal: 16, marginBottom: 8,
    borderRadius: 12, padding: 14, borderWidth: 1, borderColor: '#f44336',
  },
  orfaName: { color: '#fff', fontWeight: 'bold', fontSize: 14 },
  orfaEmail: { color: '#888', fontSize: 12, marginTop: 2 },
});
