import React, { useEffect, useState, useCallback } from 'react';
import {
  View, Text, StyleSheet, ScrollView, TouchableOpacity,
  RefreshControl, ActivityIndicator, Alert,
} from 'react-native';
import api from '../services/api';

export default function AgendaScreen() {
  const [data, setData] = useState({ disponiveis: [], meus_agendamentos: [] });
  const [refreshing, setRefreshing] = useState(false);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    try {
      const result = await api.alunoAgenda();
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

  async function handleAgendar(agendaId) {
    try {
      await api.fazerCheckin(agendaId);
      Alert.alert('Sucesso', 'Agendamento realizado!');
      load();
    } catch (e) {
      Alert.alert('Erro', e.message);
    }
  }

  async function handleCancelar(checkinId) {
    try {
      await api.cancelarCheckin(checkinId);
      Alert.alert('Cancelado', 'Agendamento cancelado');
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
      <Text style={styles.sectionTitle}>📅 Meus Agendamentos</Text>
      {data.meus_agendamentos.length === 0 ? (
        <Text style={styles.empty}>Nenhum agendamento</Text>
      ) : (
        data.meus_agendamentos.map((a, i) => (
          <View key={i} style={styles.appointmentCard}>
            <View style={styles.appointmentInfo}>
              <Text style={styles.appointmentDate}>{a.data} às {a.horario}</Text>
              <Text style={styles.appointmentProf}>{a.prof_nome}</Text>
              <Text style={[styles.appointmentStatus, {
                color: a.status === 'Presente' ? '#4caf50' : a.status === 'Ausente' ? '#f44336' : '#ff9800'
              }]}>
                {a.status}
              </Text>
            </View>
            {a.pode_desmarcar && a.status === 'Pendente' && (
              <TouchableOpacity
                style={styles.cancelBtn}
                onPress={() => handleCancelar(a.checkin_id)}
              >
                <Text style={styles.cancelBtnText}>Cancelar</Text>
              </TouchableOpacity>
            )}
          </View>
        ))
      )}

      <Text style={styles.sectionTitle}>🏋️ Aulas Disponíveis</Text>
      {data.disponiveis.length === 0 ? (
        <Text style={styles.empty}>Nenhuma aula disponível no momento</Text>
      ) : (
        data.disponiveis.map((d, i) => (
          <View key={i} style={styles.availableCard}>
            <View style={styles.availableInfo}>
              <Text style={styles.availableDate}>
                {new Date(d.data + 'T' + d.horario).toLocaleDateString('pt-BR')}
              </Text>
              <Text style={styles.availableTime}>{d.horario}</Text>
              <Text style={styles.availableVagas}>
                {d.vagas_restantes}/{d.vagas_totais} vagas
              </Text>
            </View>
            <TouchableOpacity
              style={styles.bookBtn}
              onPress={() => handleAgendar(d.id)}
            >
              <Text style={styles.bookBtnText}>Agendar</Text>
            </TouchableOpacity>
          </View>
        ))
      )}
      <View style={{ height: 40 }} />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#1a1a2e' },
  center: { flex: 1, backgroundColor: '#1a1a2e', justifyContent: 'center', alignItems: 'center' },
  sectionTitle: { fontSize: 18, fontWeight: 'bold', color: '#fff', margin: 16, marginBottom: 8 },
  empty: { color: '#888', textAlign: 'center', marginTop: 20 },
  appointmentCard: {
    backgroundColor: '#16213e', marginHorizontal: 16, marginBottom: 8,
    borderRadius: 12, padding: 14, borderWidth: 1, borderColor: '#0f3460',
    flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between',
  },
  appointmentInfo: { flex: 1 },
  appointmentDate: { color: '#fff', fontWeight: 'bold', fontSize: 14 },
  appointmentProf: { color: '#888', fontSize: 12, marginTop: 2 },
  appointmentStatus: { fontSize: 12, fontWeight: 'bold', marginTop: 2 },
  cancelBtn: { backgroundColor: '#f44336', padding: 8, borderRadius: 8, marginLeft: 12 },
  cancelBtnText: { color: '#fff', fontWeight: 'bold', fontSize: 12 },
  availableCard: {
    backgroundColor: '#16213e', marginHorizontal: 16, marginBottom: 8,
    borderRadius: 12, padding: 14, borderWidth: 1, borderColor: '#0f3460',
    flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between',
  },
  availableInfo: { flex: 1 },
  availableDate: { color: '#fff', fontWeight: 'bold', fontSize: 14 },
  availableTime: { color: '#e94560', fontSize: 16, fontWeight: 'bold', marginTop: 2 },
  availableVagas: { color: '#888', fontSize: 12, marginTop: 2 },
  bookBtn: { backgroundColor: '#4caf50', padding: 10, borderRadius: 8, marginLeft: 12 },
  bookBtnText: { color: '#fff', fontWeight: 'bold', fontSize: 13 },
});
