import React, { useEffect, useState, useCallback } from 'react';
import {
  View, Text, StyleSheet, ScrollView, TextInput, TouchableOpacity,
  RefreshControl, Alert, ActivityIndicator,
} from 'react-native';
import api from '../services/api';

export default function ProgressoScreen() {
  const [registros, setRegistros] = useState([]);
  const [refreshing, setRefreshing] = useState(false);
  const [loading, setLoading] = useState(true);
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState({
    peso: '', altura: '', sexo: 'masculino',
    braco_esq: '', braco_dir: '', cintura: '', torax: '', quadril: '',
  });

  const load = useCallback(async () => {
    try {
      const data = await api.progresso();
      setRegistros(data.registros);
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

  function updateField(field, value) {
    setForm(prev => ({ ...prev, [field]: value }));
  }

  async function handleSubmit() {
    if (!form.peso || !form.altura) {
      Alert.alert('Erro', 'Peso e altura são obrigatórios');
      return;
    }
    try {
      await api.salvarProgresso({
        ...form,
        peso: parseFloat(form.peso),
        altura: parseFloat(form.altura),
      });
      Alert.alert('Sucesso', 'Avaliação salva!');
      setShowForm(false);
      setForm({ peso: '', altura: '', sexo: 'masculino', braco_esq: '', braco_dir: '', cintura: '', torax: '', quadril: '' });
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
      <TouchableOpacity
        style={styles.addButton}
        onPress={() => setShowForm(!showForm)}
      >
        <Text style={styles.addButtonText}>
          {showForm ? 'Cancelar' : '+ Nova Avaliação'}
        </Text>
      </TouchableOpacity>

      {showForm && (
        <View style={styles.formCard}>
          <Text style={styles.formTitle}>Nova Avaliação</Text>
          <View style={styles.row}>
            <TextInput style={[styles.input, styles.half]} placeholder="Peso (kg) *"
              placeholderTextColor="#888" value={form.peso}
              onChangeText={v => updateField('peso', v)} keyboardType="decimal" />
            <TextInput style={[styles.input, styles.half]} placeholder="Altura (m) *"
              placeholderTextColor="#888" value={form.altura}
              onChangeText={v => updateField('altura', v)} keyboardType="decimal" />
          </View>
          <View style={styles.sexRow}>
            <TouchableOpacity
              style={[styles.sexBtn, form.sexo === 'masculino' && styles.sexBtnActive]}
              onPress={() => updateField('sexo', 'masculino')}
            >
              <Text style={[styles.sexText, form.sexo === 'masculino' && styles.sexTextActive]}>Masculino</Text>
            </TouchableOpacity>
            <TouchableOpacity
              style={[styles.sexBtn, form.sexo === 'feminino' && styles.sexBtnActive]}
              onPress={() => updateField('sexo', 'feminino')}
            >
              <Text style={[styles.sexText, form.sexo === 'feminino' && styles.sexTextActive]}>Feminino</Text>
            </TouchableOpacity>
          </View>
          <View style={styles.row}>
            <TextInput style={[styles.input, styles.half]} placeholder="Braço Esq (cm)"
              placeholderTextColor="#888" value={form.braco_esq}
              onChangeText={v => updateField('braco_esq', v)} keyboardType="decimal" />
            <TextInput style={[styles.input, styles.half]} placeholder="Braço Dir (cm)"
              placeholderTextColor="#888" value={form.braco_dir}
              onChangeText={v => updateField('braco_dir', v)} keyboardType="decimal" />
          </View>
          <View style={styles.row}>
            <TextInput style={[styles.input, styles.half]} placeholder="Cintura (cm)"
              placeholderTextColor="#888" value={form.cintura}
              onChangeText={v => updateField('cintura', v)} keyboardType="decimal" />
            <TextInput style={[styles.input, styles.half]} placeholder="Tórax (cm)"
              placeholderTextColor="#888" value={form.torax}
              onChangeText={v => updateField('torax', v)} keyboardType="decimal" />
          </View>
          <TextInput style={styles.input} placeholder="Quadril (cm)"
            placeholderTextColor="#888" value={form.quadril}
            onChangeText={v => updateField('quadril', v)} keyboardType="decimal" />

          <TouchableOpacity style={styles.submitBtn} onPress={handleSubmit}>
            <Text style={styles.submitBtnText}>Salvar Avaliação</Text>
          </TouchableOpacity>
        </View>
      )}

      <Text style={styles.sectionTitle}>Histórico de Avaliações</Text>
      {registros.length === 0 ? (
        <Text style={styles.empty}>Nenhuma avaliação registrada</Text>
      ) : (
        registros.map((r, i) => (
          <View key={i} style={styles.recordCard}>
            <Text style={styles.recordDate}>{r.data_registro}</Text>
            <Text style={styles.recordInfo}>Peso: {r.peso}kg | IMC: {r.imc}</Text>
            <Text style={styles.recordInfo}>{r.status_imc}</Text>
            {r.percentual_gordura > 0 && (
              <>
                <Text style={styles.recordInfo}>% Gordura: {r.percentual_gordura}%</Text>
                <Text style={styles.recordInfo}>Massa Magra: {r.massa_magra}kg</Text>
              </>
            )}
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
  addButton: {
    backgroundColor: '#e94560', margin: 16, padding: 14, borderRadius: 12,
    alignItems: 'center',
  },
  addButtonText: { color: '#fff', fontWeight: 'bold', fontSize: 16 },
  formCard: {
    backgroundColor: '#16213e', margin: 16, marginTop: 0, borderRadius: 16,
    padding: 20, borderWidth: 1, borderColor: '#0f3460',
  },
  formTitle: { fontSize: 18, fontWeight: 'bold', color: '#e94560', marginBottom: 16 },
  input: {
    backgroundColor: '#1a1a2e', borderRadius: 10, padding: 12,
    color: '#fff', fontSize: 14, borderWidth: 1, borderColor: '#0f3460', marginBottom: 8,
  },
  row: { flexDirection: 'row', gap: 8 },
  half: { flex: 1 },
  sexRow: { flexDirection: 'row', marginBottom: 8, gap: 8 },
  sexBtn: {
    flex: 1, padding: 10, borderRadius: 10, borderWidth: 1,
    borderColor: '#0f3460', alignItems: 'center',
  },
  sexBtnActive: { backgroundColor: '#e94560', borderColor: '#e94560' },
  sexText: { color: '#888' },
  sexTextActive: { color: '#fff', fontWeight: 'bold' },
  submitBtn: {
    backgroundColor: '#e94560', borderRadius: 10, padding: 14, alignItems: 'center', marginTop: 8,
  },
  submitBtnText: { color: '#fff', fontWeight: 'bold', fontSize: 15 },
  sectionTitle: { fontSize: 18, fontWeight: 'bold', color: '#fff', margin: 16, marginBottom: 8 },
  empty: { color: '#888', textAlign: 'center', marginTop: 20 },
  recordCard: {
    backgroundColor: '#16213e', marginHorizontal: 16, marginBottom: 8,
    borderRadius: 12, padding: 14, borderWidth: 1, borderColor: '#0f3460',
  },
  recordDate: { fontSize: 14, fontWeight: 'bold', color: '#e94560', marginBottom: 4 },
  recordInfo: { fontSize: 13, color: '#ccc', marginBottom: 2 },
});
