import { useEffect, useState } from 'react';
import { Users, Plus, User, AlertCircle, Apple, Activity, X } from 'lucide-react';
import * as api from '../api/client';

const EMPTY_FORM = { name: '', relationship: '', birth_date: '' };

function normalizeMember(m) {
  return {
    ...m,
    restrictions: Array.isArray(m.restrictions) ? m.restrictions : [],
    nutrition: m.nutrition || null,
  };
}

function MemberForm({ form, onChange, onSubmit, onCancel, saving, submitLabel, error, idPrefix }) {
  return (
    <form onSubmit={onSubmit} className="space-y-4">
      {error && (
        <p role="alert" className="text-sm text-red-700 bg-red-50 border border-red-200 rounded-lg px-3 py-2">
          {error}
        </p>
      )}
      <div>
        <label htmlFor={`${idPrefix}-name`} className="block text-sm font-medium text-gray-700 mb-1">
          Name <span aria-hidden="true" className="text-red-500">*</span>
        </label>
        <input
          id={`${idPrefix}-name`}
          name="name"
          type="text"
          required
          value={form.name}
          onChange={onChange}
          className="w-full px-3 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
          placeholder="e.g. Alex"
        />
      </div>
      <div>
        <label htmlFor={`${idPrefix}-relationship`} className="block text-sm font-medium text-gray-700 mb-1">
          Relationship
        </label>
        <select
          id={`${idPrefix}-relationship`}
          name="relationship"
          value={form.relationship}
          onChange={onChange}
          className="w-full px-3 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white"
        >
          <option value="">Select relationship (optional)</option>
          <option value="self">Self</option>
          <option value="spouse">Spouse</option>
          <option value="partner">Partner</option>
          <option value="child">Child</option>
          <option value="parent">Parent</option>
          <option value="sibling">Sibling</option>
          <option value="roommate">Roommate</option>
          <option value="other">Other</option>
        </select>
      </div>
      <div>
        <label htmlFor={`${idPrefix}-birth-date`} className="block text-sm font-medium text-gray-700 mb-1">
          Birth date
        </label>
        <input
          id={`${idPrefix}-birth-date`}
          name="birth_date"
          type="date"
          value={form.birth_date}
          onChange={onChange}
          className="w-full px-3 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
        />
      </div>
      <div className="flex gap-3 pt-2">
        <button
          type="button"
          onClick={onCancel}
          disabled={saving}
          className="flex-1 px-4 py-2 text-sm font-medium text-gray-700 bg-gray-100 rounded-lg hover:bg-gray-200 disabled:opacity-50"
        >
          Cancel
        </button>
        <button
          type="submit"
          disabled={saving}
          className="flex-1 px-4 py-2 text-sm font-medium text-white bg-blue-600 rounded-lg hover:bg-blue-700 disabled:opacity-50"
        >
          {saving ? 'Saving…' : submitLabel}
        </button>
      </div>
    </form>
  );
}

export default function Household() {
  const [members, setMembers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');

  const [showAddMember, setShowAddMember] = useState(false);
  const [addForm, setAddForm] = useState(EMPTY_FORM);
  const [addSaving, setAddSaving] = useState(false);
  const [addError, setAddError] = useState('');

  const [editingMember, setEditingMember] = useState(null);
  const [editForm, setEditForm] = useState(EMPTY_FORM);
  const [editSaving, setEditSaving] = useState(false);
  const [editError, setEditError] = useState('');

  useEffect(() => {
    loadMembers();
  }, []);

  const loadMembers = async () => {
    setLoading(true);
    setLoadError('');
    try {
      const data = await api.listMembers();
      setMembers((Array.isArray(data) ? data : []).map(normalizeMember));
    } catch (err) {
      // Preserve existing resilient behavior for read failures, but be honest.
      setLoadError(err?.response?.data?.detail || err?.message || "Couldn't load household members.");
      setMembers([
        normalizeMember({ id: '1', name: 'Brandon', relationship: 'self', restrictions: [], nutrition: { daily_calories: 2200, daily_protein_g: 150 } }),
      ]);
    } finally {
      setLoading(false);
    }
  };

  const openAdd = () => {
    setAddForm(EMPTY_FORM);
    setAddError('');
    setShowAddMember(true);
  };

  const closeAdd = () => {
    if (addSaving) return;
    setShowAddMember(false);
    setAddError('');
  };

  const handleAddChange = (e) => {
    const { name, value } = e.target;
    setAddForm((prev) => ({ ...prev, [name]: value }));
  };

  const handleAddSubmit = async (e) => {
    e.preventDefault();
    const name = addForm.name.trim();
    if (!name) {
      setAddError('Name is required.');
      return;
    }
    setAddSaving(true);
    setAddError('');
    try {
      const payload = {
        name,
        relationship: addForm.relationship || null,
        birth_date: addForm.birth_date || null,
      };
      const created = await api.createMember(payload);
      setMembers((prev) => [...prev, normalizeMember(created)]);
      setShowAddMember(false);
      setAddForm(EMPTY_FORM);
    } catch (err) {
      setAddError(err?.response?.data?.detail || err?.message || "Couldn't add member. Please try again.");
    } finally {
      setAddSaving(false);
    }
  };

  const openEdit = (member) => {
    setEditingMember(member);
    setEditForm({
      name: member.name || '',
      relationship: member.relationship || '',
      birth_date: member.birth_date || '',
    });
    setEditError('');
  };

  const closeEdit = () => {
    if (editSaving) return;
    setEditingMember(null);
    setEditError('');
  };

  const handleEditChange = (e) => {
    const { name, value } = e.target;
    setEditForm((prev) => ({ ...prev, [name]: value }));
  };

  const handleEditSubmit = async (e) => {
    e.preventDefault();
    if (!editingMember) return;
    const name = editForm.name.trim();
    if (!name) {
      setEditError('Name is required.');
      return;
    }
    setEditSaving(true);
    setEditError('');
    try {
      const payload = {
        name,
        relationship: editForm.relationship || null,
        birth_date: editForm.birth_date || null,
      };
      const updated = await api.updateMember(editingMember.id, payload);
      setMembers((prev) =>
        prev.map((m) => (m.id === editingMember.id ? normalizeMember({ ...m, ...updated }) : m))
      );
      setEditingMember(null);
    } catch (err) {
      setEditError(err?.response?.data?.detail || err?.message || "Couldn't save changes. Please try again.");
    } finally {
      setEditSaving(false);
    }
  };

  const totalAllergies = members.reduce((a, m) => a + (m.restrictions?.length || 0), 0);
  const avgCalories = members.length > 0
    ? Math.round(members.reduce((a, m) => a + (m.nutrition?.daily_calories || 0), 0) / members.length)
    : 0;
  const nutritionTargetCount = members.filter((m) => m.nutrition).length;

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-xl sm:text-2xl font-bold text-gray-900">Household</h2>
          <p className="text-sm text-gray-500">Manage members, allergies, and nutrition targets</p>
        </div>
        <button
          onClick={openAdd}
          className="flex items-center gap-2 px-4 py-2 text-sm font-medium text-white bg-blue-600 rounded-lg hover:bg-blue-700"
        >
          <Plus size={16} />
          Add Member
        </button>
      </div>

      {loadError && (
        <p role="status" className="text-sm text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2">
          Showing fallback data because members couldn&apos;t be loaded: {loadError}
        </p>
      )}

      {/* Household Stats */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
        <div className="bg-white rounded-xl border p-4 sm:p-6">
          <div className="flex items-center gap-3 mb-2">
            <div className="p-2 bg-blue-50 rounded-lg text-blue-600">
              <Users size={20} />
            </div>
            <p className="text-sm text-gray-500">Members</p>
          </div>
          <p className="text-3xl font-bold text-gray-900">{members.length}</p>
        </div>
        <div className="bg-white rounded-xl border p-4 sm:p-6">
          <div className="flex items-center gap-3 mb-2">
            <div className="p-2 bg-red-50 rounded-lg text-red-600">
              <AlertCircle size={20} />
            </div>
            <p className="text-sm text-gray-500">Allergies</p>
          </div>
          <p className="text-3xl font-bold text-gray-900">{totalAllergies}</p>
        </div>
        <div className="bg-white rounded-xl border p-4 sm:p-6">
          <div className="flex items-center gap-3 mb-2">
            <div className="p-2 bg-green-50 rounded-lg text-green-600">
              <Apple size={20} />
            </div>
            <p className="text-sm text-gray-500">Avg Calories</p>
          </div>
          <p className="text-3xl font-bold text-gray-900">{avgCalories}</p>
        </div>
        <div className="bg-white rounded-xl border p-4 sm:p-6">
          <div className="flex items-center gap-3 mb-2">
            <div className="p-2 bg-purple-50 rounded-lg text-purple-600">
              <Activity size={20} />
            </div>
            <p className="text-sm text-gray-500">Nutrition Targets</p>
          </div>
          <p className="text-3xl font-bold text-gray-900">{nutritionTargetCount}</p>
        </div>
      </div>

      {/* Members List */}
      <div className="bg-white rounded-xl border">
        <div className="px-4 sm:px-6 py-4 border-b">
          <h3 className="text-lg font-semibold text-gray-900">Household Members</h3>
        </div>
        <div className="divide-y">
          {loading ? (
            <div className="p-6 text-sm text-gray-500">Loading members…</div>
          ) : members.length === 0 ? (
            <div className="p-6 text-sm text-gray-500">No household members yet. Add one to get started.</div>
          ) : (
            members.map((member) => (
              <div key={member.id} className="p-4 sm:p-6">
                <div className="flex items-start justify-between gap-4">
                  <div className="flex items-start gap-4 min-w-0">
                    <div className="w-12 h-12 bg-blue-100 rounded-full flex items-center justify-center shrink-0">
                      <User size={24} className="text-blue-600" />
                    </div>
                    <div className="min-w-0">
                      <div className="flex items-center gap-2 flex-wrap">
                        <h4 className="font-medium text-gray-900">{member.name}</h4>
                        {member.relationship && (
                          <span className="px-2 py-0.5 text-xs font-medium text-gray-500 bg-gray-100 rounded">
                            {member.relationship}
                          </span>
                        )}
                      </div>

                      {member.birth_date && (
                        <p className="text-sm text-gray-500 mt-1">Born {member.birth_date}</p>
                      )}

                      {(member.restrictions?.length || 0) > 0 && (
                        <div className="flex items-center gap-2 mt-2">
                          <AlertCircle size={14} className="text-red-500" />
                          <span className="text-sm text-red-600">
                            {member.restrictions.length} dietary restriction
                            {member.restrictions.length !== 1 ? 's' : ''}
                          </span>
                        </div>
                      )}

                      {member.nutrition && (
                        <div className="mt-3 flex items-center gap-4 flex-wrap">
                          <div className="px-3 py-1 bg-green-50 rounded-lg">
                            <p className="text-xs text-gray-500">Daily Calories</p>
                            <p className="font-semibold text-green-700">{member.nutrition.daily_calories}</p>
                          </div>
                          <div className="px-3 py-1 bg-blue-50 rounded-lg">
                            <p className="text-xs text-gray-500">Protein</p>
                            <p className="font-semibold text-blue-700">{member.nutrition.daily_protein_g}g</p>
                          </div>
                        </div>
                      )}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => openEdit(member)}
                    className="text-sm font-medium text-blue-600 hover:text-blue-700 shrink-0"
                    aria-label={`Edit ${member.name}`}
                  >
                    Edit
                  </button>
                </div>
              </div>
            ))
          )}
        </div>
      </div>

      {/* Allergen Safety Panel */}
      <div className="bg-yellow-50 rounded-xl border border-yellow-200 p-4 sm:p-6">
        <div className="flex items-center gap-3 mb-4">
          <AlertCircle size={24} className="text-yellow-600" />
          <h3 className="text-lg font-semibold text-yellow-800">Allergen Safety</h3>
        </div>
        <p className="text-yellow-700 mb-4">
          The system will warn you about potential allergens based on household member profiles.
          Cross-contamination detection coming soon.
        </p>
        <div className="flex gap-2 flex-wrap">
          <span className="px-3 py-1 text-xs font-medium bg-white rounded-full text-gray-700">
            Peanuts
          </span>
          <span className="px-3 py-1 text-xs font-medium bg-white rounded-full text-gray-700">
            Tree Nuts
          </span>
          <span className="px-3 py-1 text-xs font-medium bg-white rounded-full text-gray-700">
            Dairy
          </span>
          <span className="px-3 py-1 text-xs font-medium bg-white rounded-full text-gray-700">
            Gluten
          </span>
        </div>
      </div>

      {/* Add Member Modal */}
      {showAddMember && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50" role="dialog" aria-modal="true" aria-label="Add household member">
          <div className="bg-white rounded-xl p-6 w-full max-w-md mx-4">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-lg font-semibold text-gray-900">Add Member</h3>
              <button
                type="button"
                onClick={closeAdd}
                aria-label="Close add member form"
                className="p-1 text-gray-500 hover:text-gray-700 rounded"
              >
                <X size={20} />
              </button>
            </div>
            <MemberForm
              idPrefix="add-member"
              form={addForm}
              onChange={handleAddChange}
              onSubmit={handleAddSubmit}
              onCancel={closeAdd}
              saving={addSaving}
              submitLabel="Add Member"
              error={addError}
            />
          </div>
        </div>
      )}

      {/* Edit Member Modal */}
      {editingMember && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50" role="dialog" aria-modal="true" aria-label={`Edit ${editingMember.name}`}>
          <div className="bg-white rounded-xl p-6 w-full max-w-md mx-4">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-lg font-semibold text-gray-900">Edit Member</h3>
              <button
                type="button"
                onClick={closeEdit}
                aria-label="Close edit member form"
                className="p-1 text-gray-500 hover:text-gray-700 rounded"
              >
                <X size={20} />
              </button>
            </div>
            <MemberForm
              idPrefix="edit-member"
              form={editForm}
              onChange={handleEditChange}
              onSubmit={handleEditSubmit}
              onCancel={closeEdit}
              saving={editSaving}
              submitLabel="Save Changes"
              error={editError}
            />
          </div>
        </div>
      )}
    </div>
  );
}
