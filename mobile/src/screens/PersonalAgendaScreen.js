import React, { useEffect, useState, useCallback } from 'react';
import {
  View, Text, StyleSheet, ScrollView, TouchableOpacity,
  RefreshControl, ActivityIndicator, Alert, TextInput, Modal,
} from 'react-native';
import api from '../services/api';

export default function PersonalAgendaScreen() {
  const [agenda, setAgenda] = useState([]);
  const [refreshing, setRefreshing] = useState(false);
  const [loading, setLoading] = useState(true);
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState({ data: '', horario: '', vagas: '1' });

  const load = useCallback(async () => {
    try {
      const data = await api.personalAgenda();
      setAgenda(data.agenda);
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

  async function handleCriar() {
    if (!form.data || !form.horario) {
      Alert.alert('Erro', 'Preencha data e horário');
      return;
    }
    try {
      await api.personalCriarAgenda(form.data, form.horario, parseInt(form.vagas) || 1);
      Alert.alert('Sucesso', 'Horário criado!');
      setShowForm(false);
      setForm({ data: '', horario: '', vagas: '1' });
      load();
    } catch (e) {
      Alert.alert('Erro', e.message);
    }
  }

  async function handleDeletar(id) {
    Alert.alert('Remover', 'Remover este horário?', [
      { text: 'Cancelar', style: 'cancel' },
      { text: 'Remover', style: 'destructive', onPress: async () => {
        try {
          await api.personalDeletarAgenda(id);
          load();
        } catch (e) {
          Alert.alert('Erro', e.message);
        }
      }},
    ]);
  }

  async function handleChamada(checkinId, status) {
    try {
      await api.personalChamada(checkinId, status);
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
    <View style={styles.container}>
      <TouchableOpacity style={styles.addButton} onPress={() => setShowForm(true)}>
        <Text style={styles.addButtonText}>+ Novo Horário</Text>
      </TouchableOpacity>

      <ScrollView
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} />}
      >
        {agenda.length === 0 ? (
          <Text style={styles.empty}>Nenhum horário cadastrado</Text>
        ) : (
          agenda.map((item, i) => (
            <View key={i} style={styles.agendaCard}>
              <View style={styles.agendaHeader}>
                <View>
                  <Text style={styles.agendaDate}>
                    {new Date(item.info.data + 'T' + item.info.horario).toLocaleDateString('pt-BR')}
                  </Text>
                  <Text style={styles.agendaTime}>{item.info.horario}</Text>
                  <Text style={styles.agendaVagas}>
                    {item.info.vagas_ocupadas}/{item.info.vagas_totais} vagas
                  </Text>
                </View>
                <TouchableOpacity
                  style={styles.deleteBtn}
                  onPress={() => handleDeletar(item.info.id)}
                >
                  <Text style={styles.deleteBtnText}>Remover</Text>
                </TouchableOpacity>
              </View>

              {item.alunos.length > 0 && (
                <View style={styles.alunosList}>
                  <Text style={styles.alunosTitle}>Alunos:</Text>
                  {item.alunos.map((a, j) => (
                    <View key={j} style={styles.alunoRow}>
                      <Text style={styles.alunoName}>{a.nome} {a.sobrenome}</Text>
                      <View style={styles.statusRow}>
                        <TouchableOpacity
                          style={[styles.statusBtn, a.status === 'Presente' && styles.statusBtnActive]}
                          onPress={() => handleChamada(a.checkin_id, 'Presente')}
                        >
                          <Text style={styles.statusBtnText}>✅</Text>
                        </TouchableOpacity>
                        <TouchableOpacity
                          style={[styles.statusBtn, a.status === 'Ausente' && styles.statusBtnActive]}
                          onPress={() => handleChamada(a.checkin_id, 'Ausente')}
                        >
                          <Text style={styles.statusBtnText}>❌</Text>
                        </TouchableOpacity>
                      </View>
                    </View>
                  ))}
                </View>
              )}
            </View>
          ))
        )}
        <View style={{ height: 40 }} />
      </ScrollView>

      <Modal visible={showForm} transparent animationType="slide">
        <View style={styles.modalOverlay}>
          <View style={styles.modalContent}>
            <Text style={styles.modalTitle}>Novo Horário</Text>
            <TextInput style={styles.input} placeholder="Data (YYYY-MM-DD)"
              placeholderTextColor="#888" value={form.data}
              onChangeText={v => setForm(p => ({ ...p, data: v }))} />
            <TextInput style={styles.input} placeholder="Horário (HH:MM)"
              placeholderTextColor="#888" value={form.horario}
              onChangeText={v => setForm(p => ({ ...p, horario: v }))} />
            <TextInput style={styles.input} placeholder="Vagas"
              placeholderTextColor="#888" value={form.vagas}
              onChangeText={v => setForm(p => ({ ...p, vagas: v }))}
              keyboardType="number-pad" />
            <View style={styles.modalButtons}>
              <TouchableOpacity style={styles.cancelBtn} onPress={() => setShowForm(false)}>
                <Text style={styles.btnText}>Cancelar</Text>
              </TouchableOpacity>
              <TouchableOpacity style={styles.confirmBtn} onPress={handleCriar}>
                <Text style={styles.btnText}>Criar</Text>
              </TouchableOpacity>
            </View>
          </View>
        </View>
      </Modal>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#1a1a2e' },
  center: { flex: 1, backgroundColor: '#1a1a2e', justifyContent: 'center', alignItems: 'center' },
  addButton: {
    backgroundColor: '#e94560', margin: 16, padding: 14, borderRadius: 12, alignItems: 'center',
  },
  addButtonText: { color: '#fff', fontWeight: 'bold', fontSize: 16 },
  empty: { color: '#888', textAlign: 'center', marginTop: 40 },
  agendaCard: {
    backgroundColor: '#16213e', marginHorizontal: 16, marginBottom: 12,
    borderRadius: 12, padding: 14, borderWidth: 1, borderColor: '#0f3460',
  },
  agendaHeader: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-start' },
  agendaDate: { color: '#fff', fontWeight: 'bold', fontSize: 15 },
  agendaTime: { color: '#e94560', fontSize: 18, fontWeight: 'bold', marginTop: 2 },
  agendaVagas: { color: '#888', fontSize: 12, marginTop: 2 },
  deleteBtn: { backgroundColor: '#f44336', padding: 8, borderRadius: 8 },
  deleteBtnText: { color: '#fff', fontWeight: 'bold', fontSize: 12 },
  alunosList: { marginTop: 12, borderTopWidth: 1, borderTopColor: '#0f3460', paddingTop: 12 },
  alunosTitle: { color: '#888', fontSize: 13, marginBottom: 8 },
  alunoRow: {
    flexDirection: 'row', justifyContent: 'space-between',
    alignItems: 'center', marginBottom: 6,
  },
  alunoName: { color: '#ccc', fontSize: 14 },
  statusRow: { flexDirection: 'row', gap: 4 },
  statusBtn: { padding: 6, borderRadius: 6, backgroundColor: '#0f3460' },
  statusBtnActive: { backgroundColor: '#1a1a2e' },
  statusBtnText: { fontSize: 16 },
  modalOverlay: {
    flex: 1, backgroundColor: 'rgba(0,0,0,0.7)',
    justifyContent: 'center', padding: 24,
  },
  modalContent: {
    backgroundColor: '#16213e', borderRadius: 16, padding: 24,
    borderWidth: 1, borderColor: '#0f3460',
  },
  modalTitle: { fontSize: 18, fontWeight: 'bold', color: '#fff', marginBottom: 16 },
  input: {
    backgroundColor: '#1a1a2e', borderRadius: 10, padding: 12,
    color: '#fff', fontSize: 14, borderWidth: 1, borderColor: '#0f3460', marginBottom: 8,
  },
  modalButtons: { flexDirection: 'row', justifyContent: 'space-between', marginTop: 12, gap: 8 },
  cancelBtn: { backgroundColor: '#555', borderRadius: 10, padding: 12, flex: 1, alignItems: 'center' },
  confirmBtn: { backgroundColor: '#e94560', borderRadius: 10, padding: 12, flex: 1, alignItems: 'center' },
  btnText: { color: '#fff', fontWeight: 'bold', fontSize: 13 },
});
