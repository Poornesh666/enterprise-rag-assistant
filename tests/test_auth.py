def test_login_success(client):
    response = client.post(
        "/login",
        data={
            "username": "Tony",
            "password": "password123",
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert "access_token" in data
    assert data["token_type"] == "bearer"
    
def test_login_invalid_password(client):
    response = client.post(
        "/login",
        data={
            "username": "Tony",
            "password": "wrongpassword",
        },
    )

    assert response.status_code == 401
    
def test_register_success(client):
    response = client.post(
        "/register",
        json={
            "username": "pytest_user",
            "password": "password123",
            "role": "engineering",
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["username"] == "pytest_user"
    assert data["role"] == "employee"
    
def test_register_duplicate_username(client):
    response = client.post(
        "/register",
        json={
            "username": "Tony",
            "password": "password123",
            "role": "engineering",
        },
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "Username already exists."
    
def test_login_nonexistent_user(client):
    response = client.post(
        "/login",
        data={
            "username": "nonexistent_user",
            "password": "password123",
        },
    )

    assert response.status_code == 401
    
def test_register_cannot_assign_privileged_role(client):
    response = client.post(
        "/register",
        json={
            "username": "privilege_test_user",
            "password": "testpassword123",
            "role": "c-levelexecutives",
        },
    )

    assert response.status_code == 200
    assert response.json()["role"] == "employee"

    login_response = client.post(
        "/login",
        data={
            "username": "privilege_test_user",
            "password": "testpassword123",
        },
    )

    assert login_response.status_code == 200
    assert login_response.json()["role"] == "employee"