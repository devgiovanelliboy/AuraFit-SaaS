import React, { useState } from 'react';
import {
  View, Text, TextInput, TouchableOpacity, StyleSheet,
  ScrollView, Alert, ActivityIndicator,
} from 'react-native';
import { useAuth } from '../contexts/AuthContext';

export default function RegisterScreen({ navigation }) {
  const { cadastrar } = useAuth();
  const [loading, setLoading] = useState(false);
  const [form, setForm] = useState({
    email: '', senha: '', nome: '', sobrenome: '',
    cpf: '', telefone: '', tipo: 'aluno',
    personal_vinculado: '',
  });

  function updateField(field, value) {
    setForm(prev => ({ ...prev, [field]: value }));
  }

  async function handleRegister() {
    const { email, senha, nome, sobrenome, cpf, telefone } = form;
    if (!email || !senha || !nome || !sobrenome || !cpf || !telefone) {
      Alert.alert('Erro', 'Preencha todos os campos obrigatórios');
      return;
    }
    setLoading(true);
    try {
      await cadastrar({ ...form, email: email.trim().toLowerCase() });
      Alert.alert('Sucesso', 'Cadastro realizado! Faça o login.', [
        { text: 'OK', onPress: () => navigation.goBack() },
      ]);
    } catch (e) {
      Alert.alert('Erro', e.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <ScrollView style={styles.container} contentContainerStyle={styles.content}>
      <Text style={styles.title}>Criar Conta</Text>
      <Text style={styles.subtitle}>Preencha seus dados</Text>

      <View style={styles.form}>
        <TextInput style={styles.input} placeholder="Nome *" placeholderTextColor="#888"
          value={form.nome} onChangeText={v => updateField('nome', v)} />
        <TextInput style={styles.input} placeholder="Sobrenome *" placeholderTextColor="#888"
          value={form.sobrenome} onChangeText={v => updateField('sobrenome', v)} />
        <TextInput style={styles.input} placeholder="Email *" placeholderTextColor="#888"
          value={form.email} onChangeText={v => updateField('email', v)}
          keyboardType="email-address" autoCapitalize="none" />
        <TextInput style={styles.input} placeholder="Senha *" placeholderTextColor="#888"
          value={form.senha} onChangeText={v => updateField('senha', v)} secureTextEntry />
        <TextInput style={styles.input} placeholder="CPF *" placeholderTextColor="#888"
          value={form.cpf} onChangeText={v => updateField('cpf', v)} />
        <TextInput style={styles.input} placeholder="Telefone *" placeholderTextColor="#888"
          value={form.telefone} onChangeText={v => updateField('telefone', v)} />
        <TextInput style={styles.input} placeholder="Email do Personal (opcional)"
          placeholderTextColor="#888" value={form.personal_vinculado}
          onChangeText={v => updateField('personal_vinculado', v)}
          autoCapitalize="none" />

        <TouchableOpacity style={styles.button} onPress={handleRegister} disabled={loading}>
          {loading ? <ActivityIndicator color="#fff" /> :
            <Text style={styles.buttonText}>Cadastrar</Text>}
        </TouchableOpacity>

        <TouchableOpacity style={styles.linkButton} onPress={() => navigation.goBack()}>
          <Text style={styles.linkText}>Já tem conta? Faça login</Text>
        </TouchableOpacity>
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#1a1a2e' },
  content: { padding: 24, paddingTop: 60 },
  title: { fontSize: 32, fontWeight: 'bold', color: '#fff', textAlign: 'center' },
  subtitle: { fontSize: 16, color: '#888', textAlign: 'center', marginBottom: 32, marginTop: 8 },
  form: { gap: 12 },
  input: {
    backgroundColor: '#16213e', borderRadius: 12, padding: 14,
    fontSize: 15, color: '#fff', borderWidth: 1, borderColor: '#0f3460',
  },
  button: {
    backgroundColor: '#e94560', borderRadius: 12, padding: 16,
    alignItems: 'center', marginTop: 8,
  },
  buttonText: { color: '#fff', fontSize: 18, fontWeight: 'bold' },
  linkButton: { alignItems: 'center', marginTop: 16, marginBottom: 40 },
  linkText: { color: '#e94560', fontSize: 14 },
});
